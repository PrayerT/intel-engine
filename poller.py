#!/usr/bin/env python3
"""常驻变更检测 poller —— 近实时(分钟级)监控官方源。
设计为部署到【海外 VPS】(直连墨西哥官网、无 GFW、7x24 常驻、零 agent token、VPS 本地跑 Ollama)。

循环: 每源按 interval 拉"最新发布"索引 -> diff 新 URL(seen 去重) -> 新条目: 抓正文 -> 本地摘要
       -> 入库 -> 立即匹配 -> 经各通道推送 -> 标记 seen。
官方源无 webhook, 故用高频轮询(+可选官方 RSS/邮件订阅)逼近实时; 检测到推送延迟 ≈ 轮询间隔。
"""
import time, sqlite3, json, urllib.request, urllib.parse, urllib.error, ssl, re, os, sys
sys.path.insert(0, os.path.dirname(__file__))
from engine import Store, Engine
from ingest import ingest_items
from backends import summarize, classify_trade   # classify_trade=Tier1廉价闸门; summarize=Tier2按需

UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/120 Safari/537.36"}

_INSECURE = ssl.create_default_context()
_INSECURE.check_hostname = False
_INSECURE.verify_mode = ssl.CERT_NONE

def http_get(url, timeout=25):
    req = urllib.request.Request(url, headers=UA)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read().decode("utf-8", "ignore")
    except urllib.error.URLError as e:
        # 部分政府站(如 DOF)证书链不全 -> 读公开数据, 仅对证书错误降级重试(并记录)
        if "CERTIFICATE_VERIFY" in str(getattr(e, "reason", e)) or isinstance(getattr(e, "reason", None), ssl.SSLError):
            print(f"  [http_get] SSL 验证失败, 降级非验证抓取: {url.split('//')[-1].split('/')[0]}")
            with urllib.request.urlopen(req, timeout=timeout, context=_INSECURE) as r:
                return r.read().decode("utf-8", "ignore")
        raise

def strip_html(h):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h or "")).strip()

# ---------- seen 去重存储(URL 为唯一锚) ----------
class Seen:
    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.db.execute("CREATE TABLE IF NOT EXISTS seen(url TEXT PRIMARY KEY, ts REAL)")
    def is_new(self, url):
        return self.db.execute("SELECT 1 FROM seen WHERE url=?", (url,)).fetchone() is None
    def mark(self, url):
        self.db.execute("INSERT OR IGNORE INTO seen VALUES(?,?)", (url, time.time())); self.db.commit()

# ---------- Source 适配器接口 ----------
class Source:
    name = "base"; interval = 300; region = "墨西哥"; relevance = []; body_relevance = []
    def fetch_latest(self):
        """-> [{url,title,date}] 最新条目列表(只需链接, 不必正文)。子类实现。"""
        raise NotImplementedError
    def fetch_body(self, url):
        return strip_html(http_get(url))[:6000]
    def is_relevant(self, item):
        """标题/链接命中相关关键词才处理(省钱+去噪); 官方源可留空=全收。
        用全词边界匹配, 避免 shein->Sheinbaum(总统姓)、amazon->Amazonas 这类子串误命中。"""
        if not self.relevance:
            return True
        t = (item.get("title", "") + " " + item.get("url", "")).lower()
        return any(re.search(r"\b" + re.escape(kw.lower()) + r"\b", t) for kw in self.relevance)

class RSSSource(Source):
    """官方/权威 RSS 源(最接近事件驱动): 直接解析 feed。"""
    def __init__(self, name, feed_url, interval=300, region="墨西哥", relevance=None):
        self.name, self.feed_url, self.interval, self.region = name, feed_url, interval, region
        self.relevance = relevance or []
    def fetch_latest(self):
        xml = http_get(self.feed_url); items = []
        for m in re.finditer(r"<(?:item|entry)>(.*?)</(?:item|entry)>", xml, re.S):
            b = m.group(1)
            link = re.search(r"<link[^>]*>(.*?)</link>", b) or re.search(r'<link[^>]*href="([^"]+)"', b)
            title = re.search(r"<title[^>]*>(.*?)</title>", b)
            date = re.search(r"<(?:pubDate|updated|published)>(.*?)</(?:pubDate|updated|published)>", b)
            if link:
                items.append({"url": re.sub(r"<.*?>", "", link.group(1)).strip(),
                              "title": strip_html(title.group(1)) if title else "",
                              "date": date.group(1).strip() if date else ""})
        return items

class IndexSource(Source):
    """抓列表页, 用正则提取条目链接(VPS 直连)。link_pattern 第1组=href, 第2组(可选)=标题。"""
    def __init__(self, name, index_url, link_pattern, base="", interval=300, region="墨西哥", relevance=None, body_relevance=None):
        self.name, self.index_url, self.link_pattern = name, index_url, link_pattern
        self.base, self.interval, self.region = base, interval, region
        self.relevance = relevance or []
        self.body_relevance = body_relevance or []
    def fetch_latest(self):
        html = http_get(self.index_url); items = []
        for m in re.finditer(self.link_pattern, html, re.S):
            href = m.group(1)
            items.append({"url": urllib.parse.urljoin(self.base or self.index_url, href),
                          "title": strip_html(m.group(2)) if m.lastindex and m.lastindex >= 2 else "",
                          "date": ""})
        return items

# ---------- 处理单条新条目: 抓正文 -> 本地摘要 -> 入库 -> 推送 ----------
def process_new(src, it, store, engine, model=None):
    """Tier1: 标题级外贸闸门 -> 命中才取正文、向量化、入库; 【不做摘要】(摘要留给 Tier2 按需)。
    非外贸条目直接丢弃(调用方负责 mark seen)。"""
    title = it.get("title", "") or ""
    body = None
    if len(title) < 8:                          # 标题缺失/过短(如 DOF 索引只有链接) -> 取正文才能判断
        body = src.fetch_body(it["url"])
    cls = classify_trade(title, (body or "")[:300])
    if not cls["is_trade"]:
        return None, 0                          # 非外贸 -> 丢弃, 不向量化/不入库/不摘要
    if body is None:                            # 命中且尚未取正文 -> 现在取(用于向量化与日后摘要)
        body = src.fetch_body(it["url"])
    cat = cls["category"]
    raw = {"title_zh": cls["title_zh"] or title, "summary_zh": "", "so_what": "",
           "region": src.region, "tags": [cat] if cat else [],
           "source_name": src.name, "source_url": it["url"], "recency": it.get("date", ""),
           "raw_body": body}
    added = ingest_items(store, [raw])
    return raw, added

def run_once(sources, seen, store, engine, model="qwen3.5:9b", max_new=None):
    new = 0
    for src in sources:
        if max_new and new >= max_new:
            break
        try:
            latest = src.fetch_latest()
        except Exception as e:
            print(f"[{src.name}] fetch_latest 失败: {e}"); continue
        for it in latest:
            if max_new and new >= max_new:
                break
            if not it.get("url") or not seen.is_new(it["url"]):
                continue
            if not src.is_relevant(it):
                seen.mark(it["url"]); continue   # 无关条目: 标记跳过, 不浪费摘要 API
            try:
                raw, added = process_new(src, it, store, engine, model)
                seen.mark(it["url"])
                if added:
                    new += 1; print(f"  🆕 [{src.name}] {raw['title_zh'][:42]}")
            except Exception as e:
                print(f"[{src.name}] 处理失败 {it['url']}: {e}")
    if new:
        rep = engine.run_cycle()
        print(f"  本轮新增 {new} 条 -> 触发推送 {sum(n for _, n in rep)} 人次")
    return new

def loop(sources, seen, store, engine, model="qwen3.5:9b", base_interval=300):
    print(f"poller 启动: {len(sources)} 源, 基础轮询 {base_interval}s")
    while True:
        try:
            run_once(sources, seen, store, engine, model)
        except Exception as e:
            print(f"[loop] err: {e}")
        time.sleep(base_interval)

if __name__ == "__main__":
    # 自测: 用 MockSource 验证"检测新->摘要->入库->推送"闭环(不依赖网络)
    from channels import FileChannel
    class MockSource(Source):
        name = "MOCK官方"; region = "墨西哥"
        _round = 0
        def fetch_latest(self):
            MockSource._round += 1
            base = [{"url": "https://dof.gob.mx/test/A", "title": "测试A", "date": "2026-06-15"}]
            if MockSource._round >= 2:   # 第2轮出现"新发布"
                base.append({"url": "https://dof.gob.mx/test/NEW", "title": "新政", "date": "2026-06-15"})
            return base
        def fetch_body(self, url):
            return ("Mexico publica nuevo arancel a calzado de China 35% efectivo inmediato, "
                    "DOF " + url) if "NEW" in url else "arancel general info A"
    store = Store("poller_test.db"); seen = Seen("poller_seen_test.db")
    for p in ("poller_test.db", "poller_seen_test.db"):
        if os.path.exists(p): os.remove(p)
    store = Store("poller_test.db"); seen = Seen("poller_seen_test.db")
    eng = Engine(store, [FileChannel(inbox="_n", outbox_dir="poller_outbox")])
    from engine import InboundCommand
    eng.handle_inbound(InboundCommand("file", "鞋类卖家", "墨西哥 鞋类 关税"))
    src = MockSource()
    print("--- 第1轮(只有旧条目A) ---"); run_once([src], seen, store, eng)
    print("--- 第2轮(出现新发布 NEW) ---"); run_once([src], seen, store, eng)
    print("--- 第3轮(无新增, 应0) ---"); run_once([src], seen, store, eng)
