#!/usr/bin/env python3
"""已发现信源持久化(供 ingest_daemon 轮询)。存 subs.db(随订阅状态,radar 重建不丢)。"""
import os, sqlite3, time
BASE = os.path.dirname(os.path.abspath(__file__))
SUBS = os.path.join(BASE, "subs.db")

def ensure_sources_schema(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS monitored_sources(
        domain TEXT PRIMARY KEY, name TEXT, tier TEXT, region TEXT,
        rss_url TEXT, alive INTEGER, last_seen REAL)""")

def upsert_sources(sources, region):
    c = sqlite3.connect(SUBS, timeout=30); ensure_sources_schema(c)
    now = time.time()
    for s in sources:
        c.execute("""INSERT INTO monitored_sources(domain,name,tier,region,rss_url,alive,last_seen)
                     VALUES(?,?,?,?,?,?,?)
                     ON CONFLICT(domain) DO UPDATE SET name=excluded.name, tier=excluded.tier,
                       region=excluded.region, rss_url=excluded.rss_url, alive=excluded.alive,
                       last_seen=excluded.last_seen""",
                  (s.get("domain"), s.get("name", ""), s.get("tier", "self"), region,
                   s.get("rss_url", "") or "", 1 if s.get("alive", True) else 0, now))
    c.commit(); c.close()

def feeds_with_rss():
    c = sqlite3.connect(SUBS, timeout=30); ensure_sources_schema(c); c.row_factory = sqlite3.Row
    rows = c.execute("SELECT domain,name,tier,region,rss_url FROM monitored_sources WHERE rss_url!=''").fetchall()
    c.close()
    return [dict(r) for r in rows]

def tiers_by_domain(domains):
    """批量取已知域名的 LLM 可信度 tier: {domain: tier}(只返回库里有的)。"""
    domains = [d for d in (domains or []) if d]
    if not domains:
        return {}
    c = sqlite3.connect(SUBS, timeout=30); ensure_sources_schema(c)
    q = "SELECT domain, tier FROM monitored_sources WHERE domain IN (%s)" % ",".join("?" * len(domains))
    rows = c.execute(q, domains).fetchall()
    c.close()
    return {d: t for d, t in rows if t}
