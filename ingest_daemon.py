#!/usr/bin/env python3
"""实时摄取守护: 三层(RSS增量 / 官方源轮询 / Layer3=现有 timer)抓增量 -> 闸门 -> 入库 -> 匹配订阅。
只做内容新鲜度, 不做 push。各层串行跑, 降低跨进程 radar.db 写争用。"""
import os, sys, time, sqlite3, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from engine import Store, embed, _harden
from ingest import ingest_items, make_id
import backends
from match import match_item_to_subs, active_sub_queries
from poller import http_get
import crawl, sources_store

BASE = os.path.dirname(os.path.abspath(__file__))
RADAR = os.path.join(BASE, "radar.db")
SUBS = os.path.join(BASE, "subs.db")
SEEN = os.path.join(BASE, "seen.db")     # 闸门判定负缓存: 与 poller.Seen 同库(seen.db), 独立表

# 复用 pipeline 的象限/scope 标签逻辑, 保持入库一致
from pipeline import _quad_tag, _TIER_ZH

def _already_have(iid):
    c = sqlite3.connect("file:" + RADAR + "?mode=ro", uri=True)
    try:
        r = c.execute("SELECT 1 FROM items WHERE item_id=?", (iid,)).fetchone()
    finally:
        c.close()
    return r is not None

# ---------- 闸门判定负缓存(仿 poller.Seen: 无论 accept/reject 都记, 杜绝被拒条目反复送 LLM) ----------
_VERDICT_TTL = 30 * 86400                 # 30 天过期清理, 防缓存无限增长

def _verdict_conn():
    conn = _harden(sqlite3.connect(SEEN, timeout=30))    # WAL + 30s busy_timeout, 见 engine._harden
    conn.execute("CREATE TABLE IF NOT EXISTS gate_verdicts("
                 "iid TEXT PRIMARY KEY, url TEXT, verdict TEXT, ts REAL)")
    return conn

def _judged(iid):
    """该条是否已判定过(通过或被拒均记); 已判定则跳过, 不再送 classify_trade。"""
    c = _verdict_conn()
    try:
        r = c.execute("SELECT 1 FROM gate_verdicts WHERE iid=?", (iid,)).fetchone()
    finally:
        c.close()
    return r is not None

def _record_verdict(iid, url, verdict):
    c = _verdict_conn()
    try:
        c.execute("INSERT OR REPLACE INTO gate_verdicts VALUES(?,?,?,?)", (iid, url, verdict, time.time()))
        c.execute("DELETE FROM gate_verdicts WHERE ts < ?", (time.time() - _VERDICT_TTL,))   # 顺带清过期
        c.commit()
    finally:
        c.close()

def _raw_from_classified(it, cls):
    cat = cls["category"]
    tier_zh = _TIER_ZH.get(it.get("tier"), "")
    cred = ("可信度:" + tier_zh) if tier_zh else ""
    tags = [t for t in [cat, cred, _quad_tag(cls)] if t]
    return {"title_zh": cls["title_zh"] or it.get("title", ""), "summary_zh": "", "so_what": "",
            "region": it.get("region") or "全球", "tags": tags, "scope": cls.get("scope", "vertical"),
            "source_name": it.get("source_name", ""), "source_url": it.get("url") or it.get("source_url", ""),
            "recency": it.get("date", ""), "raw_body": (it.get("_body") or it.get("body") or "")[:6000]}

def _ingest_one(raw):
    """入全局库并返回该条 item 向量(供 match)。"""
    store = Store(RADAR, subs_path=SUBS)
    ingest_items(store, [raw])
    iid = make_id(raw.get("source_url", ""), raw.get("title_zh", ""))
    c = sqlite3.connect("file:" + RADAR + "?mode=ro", uri=True)
    try:
        row = c.execute("SELECT emb FROM items WHERE item_id=?", (iid,)).fetchone()
    finally:
        c.close()
    return json.loads(row[0]) if row and row[0] else None

def process_and_route(items):
    """items: [{title, body/_body, url/source_url, date?, source_name?, region?}]。
    已存在跳过; 新条目 classify_trade 闸门 -> ingest -> match_item_to_subs。返回路由命中总数。"""
    routed = 0
    for it in items:
        url = it.get("url") or it.get("source_url", "")
        iid = make_id(url, it.get("title", ""))
        if _already_have(iid):
            continue                                    # 去重: 已入库, 不重复 classify
        if _judged(iid):
            continue                                    # 负缓存: 已判定(含被拒), 不重复送 LLM
        cls = backends.classify_trade(it.get("title", ""), (it.get("_body") or it.get("body") or "")[:300])
        if not cls["is_trade"]:
            _record_verdict(iid, url, "reject")         # 记被拒, 下一轮直接跳过
            continue
        raw = _raw_from_classified(it, cls)
        emb = _ingest_one(raw)
        if emb is None:
            continue                                    # 入库失败: 不记 accept, 允许下轮重试
        _record_verdict(iid, url, "accept")             # 入库成功才记, 与 _already_have 双保险
        routed += match_item_to_subs(raw, emb)
    return routed

def layer_official():
    """② 官方源轮询: DOF 近几日公报中, 命中活跃订阅西语词的条目(DOF 无 RSS, 靠日期索引)。"""
    queries = active_sub_queries()
    if not queries:
        return 0
    hits = crawl.dof_recent(queries, days=2)            # 实时层只看近 2 天(全量靠 Layer3)
    for h in hits:
        h["region"] = "墨西哥"                           # DOF=墨西哥官方
        h["tier"] = "official"
    total = process_and_route(hits)
    print(f"[ingest_daemon] layer_official(DOF): 命中条目 {len(hits)}, 路由 {total}")
    return total

def layer_rss():
    """① RSS 增量: 抓所有已发现且有 rss_url 的信源, 解析新条目喂入共享管线。"""
    feeds = sources_store.feeds_with_rss()
    total = 0
    for f in feeds:
        try:
            xml = http_get(f["rss_url"], timeout=12)
        except Exception:
            continue
        items = crawl._parse_rss(xml)
        for it in items:
            it["region"] = f.get("region") or ""
            it.setdefault("source_name", f.get("name", ""))
            it["tier"] = f.get("tier") or ""
        total += process_and_route(items)
    print(f"[ingest_daemon] layer_rss: {len(feeds)} feeds, 路由命中 {total}")
    return total

def _due(last, interval, now):
    return (now - last) >= interval

RSS_INTERVAL = 1200       # 20min
OFFICIAL_INTERVAL = 3600  # 1h
ANALYSIS_INTERVAL = 1800  # 30min: 增量决策分析节流窗(即 correlate/timeline 去抖窗口)
ANALYSIS_SUB_LIMIT = 25   # 每轮最多处理的订阅数(控 LLM 突发; 余量下轮补跑, 存量回补交给 backfill_analysis)

CHANNELS = None

def _channels():
    """惰性构造通道注册表。本轮 email→FileChannel(outbox); 真发改为 EmailChannel() 即可。"""
    global CHANNELS
    if CHANNELS is None:
        from channels import FileChannel
        CHANNELS = {"email": FileChannel(inbox="_none", outbox_dir=os.path.join(BASE, "outbox"))}
    return CHANNELS

def _deliver():
    """把新匹配进 sub_items、未投递的条目经通道投递(本轮 FileChannel→outbox)。"""
    import delivery
    rep = delivery.route_pending(_channels())
    if rep:
        print(f"[ingest_daemon] 投递: {sum(n for _, n in rep)} 条 / {len(rep)} 订阅")
    return rep

def _analyze():
    """增量决策分析: 为新匹配进 sub_items 的条目补 so_what/象限, 并去抖刷新关联/时间轴。
    生成层无付费门禁(免费/付费都生成); 失败下轮补跑。惰性 import 避免加重模块加载。"""
    import analysis_worker
    st = analysis_worker.run(limit=ANALYSIS_SUB_LIMIT)
    if st["subs"]:
        print(f"[ingest_daemon] 分析: {st['subs']} 订阅 / 新增 {st['analyzed']} 条 / 刷新 {st['refreshed']}")
    return st

def _referee():
    """红方审稿去噪: 对【分析已完成】但尚未审稿的 (订阅×情报) 三裁判投票, 只放行 pass 进日报/提醒。
    紧跟分析之后跑(消费 sub_item_analysis); 失败/未判下轮补判。惰性 import 避免加重模块加载。"""
    import referee
    st = referee.run(limit=ANALYSIS_SUB_LIMIT)
    if st["subs"]:
        print(f"[ingest_daemon] 红方: {st['subs']} 订阅 / 放行 {st['pass']} 毙 {st['kill']}")
    return st

def _alert():
    """Tier2 即时提醒: 红方三票全 pass ∧ 象限=重要紧急 的付费订阅条目立即推送(每日上限 2/订阅)。
    紧跟红方之后跑(消费 referee_verdicts); "即时推送"卖点的自动化兑现。惰性 import 避免加重模块加载。"""
    import alert
    st = alert.run()
    if st["alerts"]:
        print(f"[ingest_daemon] 即时提醒: 待发 {st['alerts']} / 发出 {st['sent']}")
    return st

def _tick(last, now):
    """单次调度(时间外部注入便于测试)。due 的层跑完即触发投递; 分析层按自身间隔增量补分析。
    注: last 更新为 tick 入口时刻(非层完成时刻), 间隔从开始计, 与旧 main 有微小差异可忽略。"""
    if _due(last["rss"], RSS_INTERVAL, now):
        layer_rss(); _deliver(); last["rss"] = now
    if _due(last["official"], OFFICIAL_INTERVAL, now):
        layer_official(); _deliver(); last["official"] = now
    if _due(last.get("analysis", 0.0), ANALYSIS_INTERVAL, now):   # .get 兜底旧 last(无 analysis 键)
        _analyze(); _referee(); _alert(); last["analysis"] = now   # 分析→红方去噪→Tier2 即时提醒(重要紧急即刻推)
    return last

def main(tick=60):
    """调度循环: 各层按间隔串行触发, 跑完即投递; 分析层增量补齐 per-用户决策分析。"""
    Store(RADAR, subs_path=SUBS)              # 启动即触发迁移
    last = {"rss": 0.0, "official": 0.0, "analysis": 0.0}
    print("[ingest_daemon] 启动: RSS 20min / 官方 1h / 分析+红方+即时提醒 30min")
    while True:
        try:
            _tick(last, time.time())
        except Exception as e:
            print(f"[ingest_daemon] tick err: {e}")
        time.sleep(tick)

if __name__ == "__main__":
    main()
