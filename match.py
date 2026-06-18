#!/usr/bin/env python3
"""新条目 -> 活跃订阅匹配(region + 产品锚点 cosine, 复用 pipeline._filter_decide)。复活旧 match() 的本意。"""
import os, sqlite3, json, time
BASE = os.path.dirname(os.path.abspath(__file__))
SUBS = os.path.join(BASE, "subs.db")
from ingest import make_id
from pipeline import _filter_decide

def _region_ok(item_region, sub_regions):
    if not sub_regions:
        return True
    return any(rg in (item_region or "") or (item_region or "") in rg for rg in sub_regions)

def active_sub_queries(limit=40):
    """活跃订阅的西语 queries 并集(供 DOF 轮询按词匹配)。去重保序, 截断防过量。"""
    c = sqlite3.connect(SUBS, timeout=30); c.row_factory = sqlite3.Row
    rows = c.execute("SELECT queries FROM subs WHERE channel='email'").fetchall(); c.close()
    out, seen = [], set()
    for r in rows:
        for q in (json.loads(r["queries"]) if r["queries"] else []):
            if q and q not in seen:
                seen.add(q); out.append(q)
                if len(out) >= limit:
                    return out
    return out

def match_item_to_subs(raw, item_emb):
    """命中则写 sub_items, 返回命中订阅数。item_emb 为该条目向量(ingest 已算, 调用方传入)。"""
    iid = make_id(raw.get("source_url", ""), raw.get("title_zh", ""))
    scope = raw.get("scope", "vertical"); region = raw.get("region") or ""
    c = sqlite3.connect(SUBS, timeout=30); c.row_factory = sqlite3.Row
    subs = c.execute("SELECT sub_id, regions, prod_emb FROM subs WHERE channel='email'").fetchall()
    now = time.time(); n = 0
    for s in subs:
        regions = json.loads(s["regions"]) if s["regions"] else []
        if not _region_ok(region, regions):
            continue
        prod_embs = json.loads(s["prod_emb"]) if s["prod_emb"] else []
        if not _filter_decide(scope, item_emb, prod_embs):
            continue
        c.execute("INSERT OR IGNORE INTO sub_items VALUES(?,?,?)", (s["sub_id"], iid, now)); n += 1
    c.commit(); c.close()
    return n
