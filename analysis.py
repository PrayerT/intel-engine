#!/usr/bin/env python3
"""Phase B 付费深度分析编排: 取该订阅的条目(需已有中文摘要) -> 关联分析 + 时间轴 -> 缓存到 sub_analysis。
缓存键 (sub_id, kind); 订阅重爬时由 pipeline 清除以便重算。"""
import sqlite3, json, time, os, sys, datetime
from email.utils import parsedate_to_datetime
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from backends import correlate_items, timeline_items, interpret_items
from engine import _harden          # WAL + 30s busy_timeout, 统一写连接硬化(见 engine._harden)

BASE = os.path.dirname(os.path.abspath(__file__))
RADAR = os.path.join(BASE, "radar.db")
SUBS = os.path.join(BASE, "subs.db")
_FAR = datetime.date(1900, 1, 1)
_MONTHS = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6, "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
           "ene": 1, "abr": 4, "ago": 8, "dic": 12}

def parse_date(s):
    """解析多种日期: ISO(DOF 2026-06-12) / RFC822(Google News 'Thu, 23 Apr 2026') / 英西月份。失败返回 None。"""
    if not s:
        return None
    s = s.strip()
    try:
        return datetime.date.fromisoformat(s[:10])
    except Exception:
        pass
    try:
        return parsedate_to_datetime(s).date()
    except Exception:
        pass
    import re
    m = re.search(r"(20\d{2})", s)
    if m:
        for name, mm in _MONTHS.items():
            if re.search(r"\b" + name, s.lower()):
                return datetime.date(int(m.group(1)), mm, 1)
    return None

def _items_for_sub(sub_id):
    c = sqlite3.connect(SUBS); ids = [r[0] for r in c.execute("SELECT item_id FROM sub_items WHERE sub_id=? ORDER BY rowid DESC", (sub_id,))]; c.close()
    r = sqlite3.connect(RADAR); out = []
    for iid in ids:
        row = r.execute("SELECT title,summary,recency,source_name,so_what,tags FROM items WHERE item_id=?", (iid,)).fetchone()
        if row:
            out.append({"item_id": iid, "title": row[0], "summary": row[1], "recency": row[2],
                        "source": row[3], "date": parse_date(row[2]),
                        "so_what": row[4] or "", "tags": row[5] or ""})
    r.close()
    return out

def get_analysis(sub_id, kind):
    c = sqlite3.connect(SUBS)
    try:
        row = c.execute("SELECT content FROM sub_analysis WHERE sub_id=? AND kind=?", (sub_id, kind)).fetchone()
    except Exception:
        row = None
    c.close()
    return json.loads(row[0]) if row and row[0] else None

def _save(sub_id, kind, obj):
    c = _harden(sqlite3.connect(SUBS, timeout=30))   # 防锁: WAL + 30s(与 ingest_daemon 并发写 subs.db)
    c.execute("CREATE TABLE IF NOT EXISTS sub_analysis(sub_id TEXT, kind TEXT, content TEXT, ts REAL, PRIMARY KEY(sub_id,kind))")
    c.execute("INSERT OR REPLACE INTO sub_analysis VALUES(?,?,?,?)", (sub_id, kind, json.dumps(obj, ensure_ascii=False), time.time()))
    c.commit(); c.close()

def clear(sub_id):
    c = _harden(sqlite3.connect(SUBS, timeout=30))
    try:
        c.execute("DELETE FROM sub_analysis WHERE sub_id=?", (sub_id,))
        c.execute("DELETE FROM sub_item_analysis WHERE sub_id=?", (sub_id,))
        c.commit()
    except Exception:
        pass
    c.close()

ITEM_ANALYSIS_SCHEMA = ("CREATE TABLE IF NOT EXISTS sub_item_analysis("
                        "sub_id TEXT, item_id TEXT, so_what TEXT, quadrant TEXT, ts REAL, "
                        "PRIMARY KEY(sub_id,item_id))")

def _product_for_sub(sub_id):
    c = sqlite3.connect(SUBS)
    try:
        row = c.execute("SELECT products, query_text FROM subs WHERE sub_id=?", (sub_id,)).fetchone()
    except Exception:
        row = None
    c.close()
    if not row:
        return ""
    prods = []
    if row[0]:
        try:
            prods = json.loads(row[0]) or []
        except Exception:
            prods = []
    prods = [p for p in prods if isinstance(p, str) and p]
    return " / ".join(prods) if prods else (row[1] or "")

def get_item_analysis(sub_id):
    c = sqlite3.connect(SUBS)
    try:
        rows = c.execute("SELECT item_id, so_what, quadrant FROM sub_item_analysis WHERE sub_id=?", (sub_id,)).fetchall()
    except Exception:
        rows = []
    c.close()
    return {r[0]: {"so_what": r[1] or "", "quadrant": r[2] or ""} for r in rows}

def build_item_analysis(sub_id):
    """逐条 per-用户 so_what + 象限; 增量(只补尚无行的条目)。单条情报也生成, 不受关联≥2限制。"""
    items = [it for it in _items_for_sub(sub_id) if it.get("summary")]
    if not items:
        return
    have = set(get_item_analysis(sub_id).keys())
    todo = [it for it in items if it["item_id"] not in have]
    if not todo:
        return
    res = interpret_items(_product_for_sub(sub_id), todo)
    if not res:
        return
    c = _harden(sqlite3.connect(SUBS, timeout=30))   # 防锁: WAL + 30s(daemon 增量 worker 并发写)
    c.execute(ITEM_ANALYSIS_SCHEMA)
    now = time.time()
    for r in res:
        c.execute("INSERT OR REPLACE INTO sub_item_analysis VALUES(?,?,?,?,?)",
                  (sub_id, r["item_id"], r.get("so_what", ""), r.get("quadrant", ""), now))
    c.commit(); c.close()

def build(sub_id, topic, refresh=False):
    """生成并缓存 correlation + timeline + 每条 per-用户解读(仅对已有摘要的条目)。
    refresh=False(默认, web 懒加载路径): 已缓存则跳过。
    refresh=True(daemon 增量 worker): 该订阅有新条目 -> 强制重算合并新情报; 仅算成功才覆盖(_save), 失败保留旧缓存。"""
    items = [it for it in _items_for_sub(sub_id) if it.get("summary")]
    build_item_analysis(sub_id)        # 单条也要 so_what, 不受 <2 限制
    if len(items) < 2:
        return
    if refresh or not get_analysis(sub_id, "correlation"):
        c = correlate_items(topic, items)
        if c and c.get("decisions"):
            _save(sub_id, "correlation", c)
    if refresh or not get_analysis(sub_id, "timeline"):
        chrono = sorted(items, key=lambda x: x["date"] or _FAR)
        t = timeline_items(topic, chrono, datetime.date.today().isoformat())
        if t and t.get("nodes"):
            _save(sub_id, "timeline", t)

if __name__ == "__main__":
    import hashlib
    email = sys.argv[1] if len(sys.argv) > 1 else "demo@test.com"
    topic = sys.argv[2] if len(sys.argv) > 2 else "墨西哥 鞋类"
    sid = hashlib.md5(("email:" + email).encode()).hexdigest()[:12]
    build(sid, topic)
    print("correlation:", json.dumps(get_analysis(sid, "correlation"), ensure_ascii=False)[:400])
    print("timeline:", json.dumps(get_analysis(sid, "timeline"), ensure_ascii=False)[:400])
