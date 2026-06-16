#!/usr/bin/env python3
"""入库胶水: 把抓到的官方条目 -> 向量化 -> 写入 engine.Store(去重)。
取数(WebFetch/crawl4ai)在外部完成; 这里负责 embed + 持久化 + 触发匹配推送。
去重: item_id = md5(source_url + title), 同一官方条目重复采集不会重复入库/重复推。"""
import json, hashlib, sys, os
sys.path.insert(0, os.path.dirname(__file__))
from engine import Store, IntelItem, embed

def make_id(url, title):
    # 官方法令以 URL 为唯一锚(标题措辞会变); 归一化 &amp;->& 并去尾部斜杠
    key = (url or "").replace("&amp;", "&").strip().rstrip("/")
    if not key:
        key = (title or "").strip()
    return hashlib.md5(key.encode()).hexdigest()[:12]

def ingest_items(store: Store, raw_items, default_region="墨西哥"):
    """raw_items: [{title_zh, summary_zh, so_what, region?, tags?, source_name, source_url, recency?}]"""
    existing = {it.item_id for it in store.all_items()}
    added = 0
    for r in raw_items:
        iid = make_id(r.get("source_url", ""), r.get("title_zh", ""))
        if iid in existing:
            continue  # 官方条目去重
        it = IntelItem(
            item_id=iid, title=r.get("title_zh", ""), summary=r.get("summary_zh", ""),
            so_what=r.get("so_what", ""), region=r.get("region", default_region),
            tags=r.get("tags", []) if isinstance(r.get("tags"), list) else [],
            source_name=r.get("source_name", ""), source_url=r.get("source_url", ""),
            recency=r.get("recency", ""))
        body_for_emb = (r.get("raw_body") or it.summary or "")[:1200]
        it.embedding = embed(f"{it.title} {' '.join(it.tags)} {body_for_emb}")  # 摘要缺省=空, 用正文做向量
        it.raw = (r.get("raw_body") or "")[:6000]                              # 存正文供 Tier2 按需摘要
        store.add_item(it); added += 1
    return added

if __name__ == "__main__":
    # 用法: python3 ingest.py <raw_items.json> <db_path>
    raw = json.load(open(sys.argv[1]))
    items = raw if isinstance(raw, list) else raw.get("items", [])
    store = Store(sys.argv[2] if len(sys.argv) > 2 else os.path.join(os.path.dirname(__file__), "radar.db"))
    n = ingest_items(store, items)
    print(f"新入库官方条目: {n} / 收到 {len(items)} (其余为已存在去重)")
