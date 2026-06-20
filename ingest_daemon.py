#!/usr/bin/env python3
"""实时摄取守护: 三层(RSS增量 / 官方源轮询 / Layer3=现有 timer)抓增量 -> 闸门 -> 入库 -> 匹配订阅。
只做内容新鲜度, 不做 push。各层串行跑, 降低跨进程 radar.db 写争用。"""
import os, sys, time, sqlite3, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from engine import Store, embed
from ingest import ingest_items, make_id
import backends
from match import match_item_to_subs, active_sub_queries
from poller import http_get
import crawl, sources_store

BASE = os.path.dirname(os.path.abspath(__file__))
RADAR = os.path.join(BASE, "radar.db")
SUBS = os.path.join(BASE, "subs.db")

# 复用 pipeline 的象限/scope 标签逻辑, 保持入库一致
from pipeline import _quad_tag, _TIER_ZH

def _already_have(iid):
    c = sqlite3.connect("file:" + RADAR + "?mode=ro", uri=True)
    try:
        r = c.execute("SELECT 1 FROM items WHERE item_id=?", (iid,)).fetchone()
    finally:
        c.close()
    return r is not None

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
        iid = make_id(it.get("url") or it.get("source_url", ""), it.get("title", ""))
        if _already_have(iid):
            continue                                    # 去重: 不重复 classify
        cls = backends.classify_trade(it.get("title", ""), (it.get("_body") or it.get("body") or "")[:300])
        if not cls["is_trade"]:
            continue
        raw = _raw_from_classified(it, cls)
        emb = _ingest_one(raw)
        if emb is None:
            continue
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

def _tick(last, now):
    """单次调度(时间外部注入便于测试)。due 的层跑完即触发投递。
    注: last 更新为 tick 入口时刻(非层完成时刻), 间隔从开始计, 与旧 main 有微小差异可忽略。"""
    if _due(last["rss"], RSS_INTERVAL, now):
        layer_rss(); _deliver(); last["rss"] = now
    if _due(last["official"], OFFICIAL_INTERVAL, now):
        layer_official(); _deliver(); last["official"] = now
    return last

def main(tick=60):
    """调度循环: 各层按间隔串行触发, 跑完即投递。"""
    Store(RADAR, subs_path=SUBS)              # 启动即触发迁移
    last = {"rss": 0.0, "official": 0.0}
    print("[ingest_daemon] 启动: RSS 20min / 官方 1h")
    while True:
        try:
            _tick(last, time.time())
        except Exception as e:
            print(f"[ingest_daemon] tick err: {e}")
        time.sleep(tick)

if __name__ == "__main__":
    main()
