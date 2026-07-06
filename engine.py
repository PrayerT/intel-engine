#!/usr/bin/env python3
"""出海情报雷达 · 核心框架 (channel-agnostic / 地区无关)。

设计要点(按需求):
  - 微信公众号只是众多"出入口(I/O 通道)"之一; 所有通道实现统一的 Channel 接口。
  - 核心引擎只依赖 Channel 抽象, 不关心具体通道 -> 公众号/邮件/网页/App/飞书 可插拔互换。
  - 地区是用户可变变量(订阅里的 regions 字段), 非写死墨西哥。

数据流:
  采集 -> 本地 Ollama 摘要(summarize.py) -> 入库(items)
  用户经【任意通道】发"地区+关键词" -> Channel.receive() -> 落为订阅
  引擎按【地区过滤 + bge-m3 语义关键词匹配】把新情报匹配给订阅
  -> 经该用户所在【通道】Channel.push() 推送(去重)
"""
import json, sqlite3, math, time, urllib.request, subprocess, os, smtplib, hashlib, threading
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from email.mime.text import MIMEText

OLLAMA_EMB = "http://127.0.0.1:11434/api/embeddings"
EMB_MODEL = "bge-m3"
MATCH_THRESHOLD = 0.60   # 收紧: 0.50 太松(同域情报相似度普遍偏高 -> 几乎全命中)
MATCH_TOPK = 8           # 每轮每用户最多推的命中数(防刷屏)
KNOWN_REGIONS = ["墨西哥", "拉美", "巴西", "美国", "智利", "哥伦比亚", "阿根廷", "秘鲁", "东南亚", "中东", "欧洲"]

# ========== 数据模型 ==========
@dataclass
class IntelItem:
    item_id: str; title: str; summary: str; so_what: str; region: str
    tags: list; source_name: str; source_url: str; recency: str
    embedding: list = field(default=None)
    raw: str = ""   # 原文正文片段; 供 Tier2 按需摘要使用(摘要前为空)

@dataclass
class InboundCommand:
    """用户经某通道发来的指令(订阅/改关键词/查询)。"""
    channel: str; user_addr: str; text: str; kind: str = "subscribe"

@dataclass
class OutboundAlert:
    """要推给用户的一条命中情报。"""
    title: str; summary: str; so_what: str; source_url: str; region: str; score: float

# ========== 统一通道接口 (公用接口 / 抽象) ==========
class Channel(ABC):
    """任何出入口都实现它; 引擎只依赖此接口。"""
    name = "base"
    @abstractmethod
    def receive(self) -> list:           # -> [InboundCommand]; 纯推送通道返回 []
        ...
    @abstractmethod
    def push(self, user_addr: str, alerts: list) -> bool:   # 把命中情报推给用户
        ...
    def capabilities(self) -> dict:
        return {"receive": True, "push": True, "realtime": False}
    def configured(self) -> bool:
        """通道凭证是否就绪(可真正推送)。默认 True; 需凭证的通道(Email/微信)覆盖。
        notify 路由据此决定: 未就绪则降级 FileChannel 落 outbox(向后兼容, 不丢内容)。"""
        return True
    def push_message(self, user_addr: str, subject: str, text: str, html: str = None) -> bool:
        """推送一条【预渲染文档】(日报/周报/即时提醒), 区别于逐条 alert 列表推送。
        默认退化: 整段文本当作单条 alert 经 push 推出; 富文本通道(File/Email)覆盖为原样渲染。"""
        return self.push(user_addr, [OutboundAlert(subject, text, "", "", "", 0.0)])
    def format_alerts(self, alerts) -> str:
        """通道无关的默认文案排版(子类可覆盖为富文本/卡片)。"""
        lines = [f"🛰 跨境情报雷达 · 命中 {len(alerts)} 条新动态\n"]
        for a in alerts:
            lines.append(f"【{a.region}】{a.title}\n{a.summary}\n💡 {a.so_what}\n🔗 {a.source_url}\n")
        return "\n".join(lines)

# ========== 向量 / 匹配 ==========
def embed(text):
    # 后端抽象: 本地 Ollama 或 SiliconFlow API(见 backends.py, 按环境切换)
    from backends import embed as _e
    return _e(text)

def cosine(a, b):
    s = sum(x*y for x, y in zip(a, b)); na = math.sqrt(sum(x*x for x in a)); nb = math.sqrt(sum(y*y for y in b))
    return s / (na*nb + 1e-9)

# ========== 存储 ==========
ITEMS_SCHEMA = """
CREATE TABLE IF NOT EXISTS items(
  item_id TEXT PRIMARY KEY, title TEXT, summary TEXT, so_what TEXT, region TEXT,
  tags TEXT, source_name TEXT, source_url TEXT, recency TEXT, emb TEXT, raw TEXT);
"""
SUBS_SCHEMA = """
CREATE TABLE IF NOT EXISTS subs(
  sub_id TEXT PRIMARY KEY, channel TEXT, user_addr TEXT,
  regions TEXT, keywords TEXT, query_text TEXT, emb TEXT,
  status TEXT, expanded TEXT, expand_note TEXT, last_crawl REAL,
  products TEXT, prod_emb TEXT, queries TEXT,
  UNIQUE(channel, user_addr));
CREATE TABLE IF NOT EXISTS deliveries(
  sub_id TEXT, item_id TEXT, ts REAL, PRIMARY KEY(sub_id, item_id));
CREATE TABLE IF NOT EXISTS entitlements(
  user_addr TEXT PRIMARY KEY, tier TEXT, ts REAL);
CREATE TABLE IF NOT EXISTS sub_items(
  sub_id TEXT, item_id TEXT, ts REAL, PRIMARY KEY(sub_id, item_id));
CREATE TABLE IF NOT EXISTS sub_analysis(
  sub_id TEXT, kind TEXT, content TEXT, ts REAL, PRIMARY KEY(sub_id, kind));
"""
SUBS_MIGRATE = ["status TEXT", "expanded TEXT", "expand_note TEXT", "last_crawl REAL",
                "products TEXT", "prod_emb TEXT", "queries TEXT"]   # 旧 subs 表补列

# 并发加固: ThreadingHTTPServer 下 populate_sub/refresh_all 多线程并发写 radar.db。
# _WRITE_LOCK 进程内串行化所有 Store 写 -> 杜绝写-写争用(默认 5s timeout 等不到锁会抛 "database is locked")。
# _harden 给连接开 WAL(读 dashboard/enrich 不再阻塞写)+ 30s busy_timeout(兜底跨进程, 如 backfill 脚本)。
_WRITE_LOCK = threading.Lock()

def _harden(conn):
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=30000")
    return conn

class Store:
    """items 存 radar.db; subs+deliveries 存独立 subs.db -> 重建/清空情报库不影响用户订阅。"""
    def __init__(self, path, subs_path=None):
        self.db = _harden(sqlite3.connect(path, timeout=30)); self.db.executescript(ITEMS_SCHEMA)
        try:                       # 旧库迁移: 补 raw 列(已存在则忽略)
            self.db.execute("ALTER TABLE items ADD COLUMN raw TEXT"); self.db.commit()
        except sqlite3.OperationalError:
            pass
        if not subs_path:
            subs_path = os.path.join(os.path.dirname(os.path.abspath(path)) or ".", "subs.db")
        self.sdb = _harden(sqlite3.connect(subs_path, timeout=30)); self.sdb.executescript(SUBS_SCHEMA)
        for col in SUBS_MIGRATE:               # 旧 subs 表补列(已存在则忽略)
            try:
                self.sdb.execute(f"ALTER TABLE subs ADD COLUMN {col}"); self.sdb.commit()
            except sqlite3.OperationalError:
                pass
    def add_item(self, it: IntelItem):
        with _WRITE_LOCK:                      # 进程内写锁: 杜绝并发线程同时写 radar.db
            self.db.execute("INSERT OR REPLACE INTO items VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (it.item_id, it.title, it.summary, it.so_what, it.region, json.dumps(it.tags, ensure_ascii=False),
                 it.source_name, it.source_url, it.recency, json.dumps(it.embedding), it.raw or "")); self.db.commit()
    def all_items(self):
        out = []
        for r in self.db.execute("SELECT item_id,title,summary,so_what,region,tags,source_name,source_url,recency,emb,raw FROM items"):
            out.append(IntelItem(r[0], r[1], r[2], r[3], r[4], json.loads(r[5]), r[6], r[7], r[8],
                                 json.loads(r[9]) if r[9] else None, r[10] if len(r) > 10 and r[10] else ""))
        return out
    def upsert_sub(self, channel, user_addr, regions, keywords, query_text, emb):
        sub_id = hashlib.md5(f"{channel}:{user_addr}".encode()).hexdigest()[:12]
        self.sdb.execute("INSERT OR REPLACE INTO subs VALUES(?,?,?,?,?,?,?)",
            (sub_id, channel, user_addr, json.dumps(regions, ensure_ascii=False),
             json.dumps(keywords, ensure_ascii=False), query_text, json.dumps(emb))); self.sdb.commit()
        return sub_id
    def all_subs(self):
        return [dict(sub_id=r[0], channel=r[1], user_addr=r[2], regions=json.loads(r[3]),
                     keywords=json.loads(r[4]), query_text=r[5], emb=json.loads(r[6]))
                for r in self.sdb.execute("SELECT sub_id,channel,user_addr,regions,keywords,query_text,emb FROM subs")]
    def delivered(self, sub_id, item_id):
        return self.sdb.execute("SELECT 1 FROM deliveries WHERE sub_id=? AND item_id=?", (sub_id, item_id)).fetchone() is not None
    def mark_delivered(self, sub_id, item_id):
        self.sdb.execute("INSERT OR IGNORE INTO deliveries VALUES(?,?,?)", (sub_id, item_id, time.time())); self.sdb.commit()

# ========== Tier2 懒摘要(按需) ==========
def _fetch_article_body(url):
    """RSS/gnews 只给标题+链接、无正文时, 按 URL 抓一次正文(供摘要)。失败或过短返回 ''。"""
    if not url:
        return ""
    try:
        from poller import http_get, strip_html
        body = strip_html(http_get(url))[:6000]
    except Exception:
        return ""
    return body if len(body) >= 200 else ""

def ensure_summary(conn, item_id):
    """若该条尚无中文摘要且存有正文, 调用 summarize 生成并回写缓存; 否则原样返回。
    conn: 指向 radar.db 的 sqlite3 连接(web 与引擎共用同一库文件)。返回 summary_zh。
    成本控制核心: 摘要这步只在真有人看(dashboard 命中/点开)时才花钱, 长尾不摘要=¥0。"""
    row = conn.execute("SELECT summary, raw, title, source_name, source_url, recency, tags FROM items WHERE item_id=?",
                       (item_id,)).fetchone()
    if not row:
        return ""
    summary, raw, title, sname, surl, rec, old_tags_json = row[0], row[1], row[2], row[3], row[4], row[5], row[6]
    if summary:
        return summary          # 已摘要 -> 直接用缓存
    if not raw:                 # 无正文(RSS/gnews 只给链接) -> 按 URL 抓一次并缓存; 抓不到才放弃
        raw = _fetch_article_body(surl)
        if not raw:
            return ""
        conn.execute("UPDATE items SET raw=? WHERE item_id=?", (raw, item_id)); conn.commit()
    from backends import summarize
    s = summarize(raw, source=sname or "", url=surl or "", recency=rec or "")
    summary_zh = s.get("summary_zh") or ""
    title_zh = s.get("title_zh") or title or ""
    cat = s.get("category", "")
    old_tags = json.loads(old_tags_json) if old_tags_json else []
    preserved = [t for t in old_tags if t.startswith("可信度:") or t.startswith("象限:")]
    merged, seen = [], set()
    for t in ([cat] if cat else []) + (s.get("tags") or []) + preserved:
        if t and t not in seen:
            seen.add(t); merged.append(t)
    conn.execute("UPDATE items SET summary=?, title=?, tags=? WHERE item_id=?",
                 (summary_zh, title_zh, json.dumps(merged, ensure_ascii=False), item_id)); conn.commit()
    return summary_zh

# ========== 订阅解析 ==========
def parse_subscription(text):
    """ '墨西哥 鞋类 海外仓' -> regions=['墨西哥'], keywords=['鞋类','海外仓'] """
    toks = [t for t in text.replace("，", " ").replace(",", " ").split() if t]
    regions = [t for t in toks if any(t.startswith(r) or r.startswith(t) for r in KNOWN_REGIONS)]
    keywords = [t for t in toks if t not in regions]
    return regions, keywords

# ========== 核心引擎: 匹配 + 去重分发 ==========
class Engine:
    def __init__(self, store: Store, channels: list):
        self.store = store
        self.channels = {c.name: c for c in channels}

    def handle_inbound(self, cmd: InboundCommand):
        regions, keywords = parse_subscription(cmd.text)
        query = (" ".join(regions) + " " + " ".join(keywords)).strip()
        emb = embed(query)
        sid = self.store.upsert_sub(cmd.channel, cmd.user_addr, regions, keywords, query, emb)
        return sid, regions, keywords

    def match_for_sub(self, sub, items):
        hits = []
        for it in items:
            if sub["regions"] and not any(rg in (it.region or "") or (it.region or "") in rg for rg in sub["regions"]):
                continue  # 地区过滤
            if self.store.delivered(sub["sub_id"], it.item_id):
                continue  # 去重
            score = cosine(sub["emb"], it.embedding)
            if score >= MATCH_THRESHOLD:
                hits.append((score, it))
        hits.sort(key=lambda x: x[0], reverse=True)
        return hits[:MATCH_TOPK]

    def run_cycle(self):
        # 1) 收取各通道新指令 -> 落订阅
        for ch in self.channels.values():
            for cmd in ch.receive():
                self.handle_inbound(cmd)
        # 2) 匹配 + 经各自通道推送(去重)
        items = self.store.all_items()
        report = []
        for sub in self.store.all_subs():
            hits = self.match_for_sub(sub, items)
            if not hits:
                continue
            alerts = [OutboundAlert(it.title, it.summary, it.so_what, it.source_url, it.region, round(sc, 3))
                      for sc, it in hits]
            ch = self.channels.get(sub["channel"])
            if ch and ch.push(sub["user_addr"], alerts):
                for _, it in hits:
                    self.store.mark_delivered(sub["sub_id"], it.item_id)
                report.append((sub, len(alerts)))
        return report
