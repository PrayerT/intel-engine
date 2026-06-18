# 实时情报摄取子系统 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 新外贸情报在几分钟内(而非次日)进入相关订阅的 feed,地区/品类无关,由独立 `intel-ingest` 守护服务驱动三层摄取。

**Architecture:** 独立 always-on 守护进程 `ingest_daemon.py`(systemd `intel-ingest.service`),内部调度循环按三种节奏跑:① RSS 增量(~20min,抓已发现信源中带 `rss_url` 的)② 官方源轮询(~1h,DOF 等无 RSS 官方源,复用 `crawl.dof_recent`)③ 每日重发现(已由现有 `intel-refresh.timer` 覆盖)。每条新条目 → `classify_trade` 闸门 → `ingest_items` 入全局库 → `match_item_to_subs`(按 region + 产品锚点 cosine 复用相关性过滤)写入命中订阅的 `sub_items`。只做内容新鲜度,不做 push。

**Tech Stack:** Python 3.12 stdlib(sqlite3/urllib/re/threading)、systemd、pytest;复用 `discover.py`/`backends.classify_trade`/`ingest.ingest_items`/`pipeline._filter_decide`/`crawl._parse_rss`/`crawl.dof_recent`/`engine.cosine`/`engine.embed`;radar.db 已是 WAL + busy_timeout=30000(跨进程写靠它兜底,进程内 `_WRITE_LOCK` 只管单进程)。

---

## 设计要点与现状盘点(实现前必读)

- **复用已存在**:`crawl._parse_rss(xml)`(RSS item 解析)、`crawl.dof_recent(queries,days,max_hit)`(DOF 日期索引轮询,Layer 2 核心)、`poller.http_get`(TLS 容错抓取)、`backends.classify_trade`(含 `scope`)、`ingest.ingest_items`/`make_id`(item_id 稳定去重)、`pipeline._filter_decide(scope,item_emb,prod_embs)`(相关性判定)、`engine.cosine/embed`。
- **去重**:item_id = md5(url+title) 稳定;摄取前用"item 是否已在 items 表"判断,跳过已处理条目,**避免每轮重复 classify**(省 LLM)。
- **Layer 3 已存在**:`intel-refresh.timer`(每日 09:00 跑 `pipeline.py refresh` → `refresh_all` → 对活跃订阅重 `populate_sub` → 全量重发现)。本计划只需让 `populate_sub` 顺带持久化信源与订阅锚点(Task 1/2),Layer 3 即自动喂饱 Layer 1/2 的"待轮询信源"与"订阅匹配锚点"。
- **跨进程并发**:daemon 与 web 是两个进程,`engine._WRITE_LOCK` 只在进程内串行;跨进程写 radar.db/subs.db 靠 WAL + `busy_timeout=30000`(已上线)兜底。daemon 各层**串行**跑(不在 daemon 内再开并发写),把跨进程争用降到最低。
- **新增持久化**:`subs` 表加 `products`/`prod_emb`/`queries`(供 match 与 DOF 轮询);新表 `monitored_sources`(供 RSS 轮询)。两者都在 subs.db(随订阅状态,radar 重建不丢)。

## File Structure

| 文件 | 职责 |
|---|---|
| `sources_store.py`(新) | `monitored_sources` 表读写:`upsert_sources(sources, region)`、`feeds_with_rss()`、`ensure_sources_schema(conn)` |
| `match.py`(新) | `match_item_to_subs(raw, item_emb)`:新条目→活跃订阅(region + `_filter_decide`)→写 `sub_items`;`active_sub_queries()`:活跃订阅的西语 queries 并集(供 DOF 轮询) |
| `ingest_daemon.py`(新) | 守护进程:调度循环 + 三层入口 + `process_and_route(raws)`(闸门→ingest→match 共享管线) |
| `intel-ingest.service`(新) | systemd 单元(always-on, Restart=always) |
| `pipeline.py`(改) | `_merge_discoveries` 合并 `queries`;`populate_sub` 持久化 sub 锚点(products/prod_emb/queries)+ 调 `sources_store.upsert_sources` |
| `engine.py`(改) | `SUBS_SCHEMA` 加 `products/prod_emb/queries` 列 + `SUBS_MIGRATE` 补列 |
| `deploy.sh`(改) | 同步 `intel-ingest.service` + 重启 |
| `sources_store_test.py` / `match_test.py` / `ingest_daemon_test.py`(新) | 单测(pytest + monkeypatch + tmp_path) |

---

## Task 1: subs 表持久化订阅锚点(products / prod_emb / queries)

**Files:**
- Modify: `engine.py`(`SUBS_SCHEMA` ~line 80、`SUBS_MIGRATE` ~line 94)
- Modify: `pipeline.py`(`_merge_discoveries` 合并 queries;`populate_sub` 写锚点)
- Test: `sub_anchor_test.py`(新)

- [ ] **Step 1: 写失败测试** — `_merge_discoveries` 合并 queries 并集

```python
# sub_anchor_test.py
import pipeline
def test_merge_discoveries_unions_queries():
    discs = [
        {"region": "墨西哥", "sources": [], "candidates": [], "products": ["LED灯"], "queries": ["q1", "q2"]},
        {"region": "墨西哥", "sources": [], "candidates": [], "products": ["灯具"], "queries": ["q2", "q3"]},
    ]
    m = pipeline._merge_discoveries(discs)
    assert m["products"] == ["LED灯", "灯具"]
    assert m["queries"] == ["q1", "q2", "q3"]      # 去重保序
```

- [ ] **Step 2: 跑测试确认失败** — `python3 -m pytest sub_anchor_test.py -v` → FAIL(`KeyError: 'queries'` 或缺键)

- [ ] **Step 3: 实现** — `_merge_discoveries` 加 queries 合并(现有函数已合并 products,在其循环内补 queries)

```python
    # pipeline.py _merge_discoveries: 在 regions, products 旁加 queries 累积
    regions, products, queries = [], [], []
    for d in discs:
        ...
        for q in (d.get("queries") or []):
            if q and q not in queries:
                queries.append(q)
    return {"region": "/".join(regions), "sources": sources, "candidates": cands,
            "products": products, "queries": queries}
```

- [ ] **Step 4: subs schema 加列** — `engine.py`

```python
# SUBS_SCHEMA 的 subs 表 CREATE 末尾列补充(向后兼容靠 SUBS_MIGRATE,这里更新新建库的定义):
#   ... last_crawl REAL, products TEXT, prod_emb TEXT, queries TEXT,
# SUBS_MIGRATE 追加:
SUBS_MIGRATE = ["status TEXT", "expanded TEXT", "expand_note TEXT", "last_crawl REAL",
                "products TEXT", "prod_emb TEXT", "queries TEXT"]
```

- [ ] **Step 5: populate_sub 持久化锚点** — `pipeline.py`,在 `_set_status(email,"ready",...)` 之后追加一次 UPDATE

```python
        # 持久化订阅锚点(供 ingest_daemon 的 match / DOF 轮询复用; 无产品则 prod_emb 存 [])
        try:
            pe = json.dumps(prod_embs, ensure_ascii=False)
            c2 = sqlite3.connect(SUBS, timeout=30)
            c2.execute("UPDATE subs SET products=?, prod_emb=?, queries=? WHERE channel='email' AND user_addr=?",
                       (json.dumps(disc.get("products") or [], ensure_ascii=False), pe,
                        json.dumps(disc.get("queries") or [], ensure_ascii=False), email))
            c2.commit(); c2.close()
        except Exception as e:
            print(f"[populate_sub] 锚点持久化失败: {e}")
```

- [ ] **Step 6: 跑测试 + 提交**

```bash
python3 -m pytest sub_anchor_test.py -v        # PASS
git add engine.py pipeline.py sub_anchor_test.py
git commit -m "feat(pipeline): 持久化订阅锚点(products/prod_emb/queries)供实时摄取复用"
```

---

## Task 2: monitored_sources 表 + sources_store.py

**Files:**
- Create: `sources_store.py`
- Modify: `pipeline.py`(`populate_sub` 调 `upsert_sources`)
- Test: `sources_store_test.py`

- [ ] **Step 1: 写失败测试**

```python
# sources_store_test.py
import sources_store, sqlite3
def test_upsert_and_query_rss(tmp_path, monkeypatch):
    db = str(tmp_path / "subs.db")
    monkeypatch.setattr(sources_store, "SUBS", db)
    srcs = [
        {"domain": "dof.gob.mx", "name": "DOF", "tier": "official", "rss_url": ""},
        {"domain": "eleconomista.com.mx", "name": "El Eco", "tier": "authority",
         "rss_url": "https://www.eleconomista.com.mx/rss/home.xml"},
    ]
    sources_store.upsert_sources(srcs, "墨西哥")
    sources_store.upsert_sources(srcs, "墨西哥")          # 幂等
    feeds = sources_store.feeds_with_rss()
    assert len(feeds) == 1 and feeds[0]["domain"] == "eleconomista.com.mx"
```

- [ ] **Step 2: 跑测试确认失败** — `python3 -m pytest sources_store_test.py -v` → FAIL(`ModuleNotFoundError: sources_store`)

- [ ] **Step 3: 实现 `sources_store.py`**

```python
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
```

- [ ] **Step 4: populate_sub upsert 信源** — `pipeline.py`,在持久化锚点附近

```python
        try:
            import sources_store
            sources_store.upsert_sources(sources, disc.get("region") or "")
        except Exception as e:
            print(f"[populate_sub] 信源持久化失败: {e}")
```

- [ ] **Step 5: 跑测试 + 提交**

```bash
python3 -m pytest sources_store_test.py -v     # PASS
git add sources_store.py pipeline.py sources_store_test.py
git commit -m "feat: 持久化已发现信源(monitored_sources)供实时轮询"
```

---

## Task 3: match.py — 新条目匹配活跃订阅

**Files:**
- Create: `match.py`
- Test: `match_test.py`

- [ ] **Step 1: 写失败测试**(monkeypatch SUBS,建临时订阅,验证 region + 产品 cosine 命中/不命中)

```python
# match_test.py
import match, sqlite3, json
def _seed(db):
    c = sqlite3.connect(db)
    c.execute("""CREATE TABLE subs(sub_id TEXT PRIMARY KEY, channel TEXT, user_addr TEXT,
        regions TEXT, prod_emb TEXT)""")
    c.execute("CREATE TABLE sub_items(sub_id TEXT, item_id TEXT, ts REAL, PRIMARY KEY(sub_id,item_id))")
    # LED 订阅: 产品锚点 [1,0]; 鞋类订阅: 锚点 [0,1]; 都在墨西哥
    c.execute("INSERT INTO subs VALUES('led','email','led@x','[\"墨西哥\"]','[[1.0,0.0]]')")
    c.execute("INSERT INTO subs VALUES('shoe','email','shoe@x','[\"墨西哥\"]','[[0.0,1.0]]')")
    c.commit(); c.close()

def test_match_routes_by_product(tmp_path, monkeypatch):
    db = str(tmp_path / "subs.db"); _seed(db)
    monkeypatch.setattr(match, "SUBS", db)
    raw = {"region": "墨西哥", "scope": "vertical", "source_url": "http://x/led1", "title_zh": "LED进口"}
    n = match.match_item_to_subs(raw, [1.0, 0.0])      # 像 LED 的条目
    assert n == 1
    c = sqlite3.connect(db)
    hit = [r[0] for r in c.execute("SELECT sub_id FROM sub_items").fetchall()]; c.close()
    assert hit == ["led"]                               # 只进 LED 订阅, 不进鞋类
```

- [ ] **Step 2: 跑测试确认失败** — `python3 -m pytest match_test.py -v` → FAIL(`ModuleNotFoundError: match`)

- [ ] **Step 3: 实现 `match.py`**

```python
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
```

- [ ] **Step 4: 跑测试 + 提交**

```bash
python3 -m pytest match_test.py -v             # PASS
git add match.py match_test.py
git commit -m "feat(match): 新条目按 region+产品锚点匹配活跃订阅"
```

---

## Task 4: ingest_daemon.py — 共享管线 process_and_route

**Files:**
- Create: `ingest_daemon.py`
- Test: `ingest_daemon_test.py`

- [ ] **Step 1: 写失败测试** — `process_and_route`:已存在 item 跳过 classify;新 item 过闸门→ingest→match

```python
# ingest_daemon_test.py
import ingest_daemon, backends, ingest as ingest_mod
def test_process_and_route_gates_and_routes(monkeypatch):
    calls = {"classify": 0, "matched": []}
    monkeypatch.setattr(backends, "classify_trade",
        lambda t, s="": (calls.__setitem__("classify", calls["classify"]+1) or
                         {"is_trade": "LED" in t, "title_zh": t, "category": "关税",
                          "importance": "high", "urgency": "high", "scope": "vertical"}))
    monkeypatch.setattr(ingest_daemon, "_already_have", lambda iid: False)
    monkeypatch.setattr(ingest_daemon, "_ingest_one", lambda raw: [0.1, 0.2])   # 返回 item_emb
    monkeypatch.setattr(ingest_daemon, "match_item_to_subs", lambda raw, emb: calls["matched"].append(raw["title_zh"]) or 1)
    raws = [{"title": "LED灯进口新规", "body": "...", "source_url": "u1"},
            {"title": "鞋类反倾销", "body": "...", "source_url": "u2"}]
    ingest_daemon.process_and_route(raws)
    assert calls["matched"] == ["LED灯进口新规"]    # 只有 is_trade 的被路由
```

- [ ] **Step 2: 跑测试确认失败** — `python3 -m pytest ingest_daemon_test.py -v` → FAIL(`ModuleNotFoundError: ingest_daemon`)

- [ ] **Step 3: 实现 `ingest_daemon.py`(共享管线部分)**

```python
#!/usr/bin/env python3
"""实时摄取守护: 三层(RSS增量 / 官方源轮询 / Layer3=现有 timer)抓增量 -> 闸门 -> 入库 -> 匹配订阅。
只做内容新鲜度, 不做 push。各层串行跑, 降低跨进程 radar.db 写争用。"""
import os, sys, time, sqlite3, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from engine import Store, embed
from ingest import ingest_items, make_id
from backends import classify_trade
from match import match_item_to_subs

BASE = os.path.dirname(os.path.abspath(__file__))
RADAR = os.path.join(BASE, "radar.db")
SUBS = os.path.join(BASE, "subs.db")

# 复用 pipeline 的象限/scope 标签逻辑, 保持入库一致
from pipeline import _quad_tag

def _already_have(iid):
    c = sqlite3.connect("file:" + RADAR + "?mode=ro", uri=True); 
    try:
        r = c.execute("SELECT 1 FROM items WHERE item_id=?", (iid,)).fetchone()
    finally:
        c.close()
    return r is not None

def _raw_from_classified(it, cls):
    cat = cls["category"]
    tags = [t for t in [cat, _quad_tag(cls)] if t]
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
        cls = classify_trade(it.get("title", ""), (it.get("_body") or it.get("body") or "")[:300])
        if not cls["is_trade"]:
            continue
        raw = _raw_from_classified(it, cls)
        emb = _ingest_one(raw)
        if emb is None:
            continue
        routed += match_item_to_subs(raw, emb)
    return routed
```

- [ ] **Step 4: 跑测试 + 提交**

```bash
python3 -m pytest ingest_daemon_test.py -v     # PASS
git add ingest_daemon.py ingest_daemon_test.py
git commit -m "feat(ingest_daemon): 共享摄取管线(去重→闸门→入库→匹配订阅)"
```

---

## Task 5: Layer 1 — RSS 增量

**Files:**
- Modify: `ingest_daemon.py`(加 `layer_rss()`)
- Test: `ingest_daemon_test.py`(追加)

- [ ] **Step 1: 写失败测试** — `layer_rss` 对每个有 RSS 的源抓取解析,喂给 `process_and_route`

```python
def test_layer_rss_fetches_each_feed(monkeypatch):
    import ingest_daemon, sources_store, crawl
    monkeypatch.setattr(sources_store, "feeds_with_rss",
        lambda: [{"domain": "a.com", "rss_url": "http://a/feed", "region": "墨西哥", "name": "A"}])
    monkeypatch.setattr(ingest_daemon, "http_get", lambda u, **k: "<rss>...</rss>")
    monkeypatch.setattr(crawl, "_parse_rss", lambda xml: [{"url": "http://a/x", "title": "LED新规", "date": "", "source_name": "A"}])
    seen = []
    monkeypatch.setattr(ingest_daemon, "process_and_route", lambda items: seen.extend(items) or 0)
    ingest_daemon.layer_rss()
    assert seen and seen[0]["title"] == "LED新规" and seen[0]["region"] == "墨西哥"
```

- [ ] **Step 2: 跑测试确认失败** — FAIL(`AttributeError: layer_rss`)

- [ ] **Step 3: 实现** — `ingest_daemon.py` 顶部加 `from poller import http_get`、`import crawl, sources_store`;函数:

```python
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
        total += process_and_route(items)
    print(f"[ingest_daemon] layer_rss: {len(feeds)} feeds, 路由命中 {total}")
    return total
```

- [ ] **Step 4: 跑测试 + 提交**

```bash
python3 -m pytest ingest_daemon_test.py -v     # PASS
git add ingest_daemon.py ingest_daemon_test.py
git commit -m "feat(ingest_daemon): Layer1 RSS 增量摄取"
```

---

## Task 6: Layer 2 — 官方源轮询(DOF,复用 dof_recent)

**Files:**
- Modify: `ingest_daemon.py`(加 `layer_official()`)
- Modify: `match.py`(加 `active_sub_queries()`)
- Test: `match_test.py` / `ingest_daemon_test.py`(追加)

- [ ] **Step 1: 写失败测试** — `active_sub_queries` 取活跃订阅 queries 并集

```python
# match_test.py 追加
def test_active_sub_queries_union(tmp_path, monkeypatch):
    db = str(tmp_path / "subs.db")
    c = sqlite3.connect(db)
    c.execute("CREATE TABLE subs(sub_id TEXT, channel TEXT, user_addr TEXT, queries TEXT)")
    c.execute("INSERT INTO subs VALUES('a','email','a@x','[\"arancel LED\",\"NOM\"]')")
    c.execute("INSERT INTO subs VALUES('b','email','b@x','[\"NOM\",\"DOF reforma\"]')")
    c.commit(); c.close()
    import match; monkeypatch.setattr(match, "SUBS", db)
    qs = match.active_sub_queries()
    assert qs == ["arancel LED", "NOM", "DOF reforma"]
```

- [ ] **Step 2: 跑测试确认失败** — FAIL(`AttributeError: active_sub_queries`)

- [ ] **Step 3: 实现** — `match.py` 加:

```python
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
```

- [ ] **Step 4: 实现 `layer_official`** — `ingest_daemon.py`,复用 `crawl.dof_recent`

```python
from match import match_item_to_subs, active_sub_queries
import crawl

def layer_official():
    """② 官方源轮询: DOF 近几日公报中, 命中活跃订阅西语词的条目(DOF 无 RSS, 靠日期索引)。"""
    queries = active_sub_queries()
    if not queries:
        return 0
    hits = crawl.dof_recent(queries, days=2)            # 实时层只看近 2 天(全量靠 Layer3)
    for h in hits:
        h["region"] = "墨西哥"                           # DOF=墨西哥官方
    total = process_and_route(hits)
    print(f"[ingest_daemon] layer_official(DOF): 命中条目 {len(hits)}, 路由 {total}")
    return total
```

- [ ] **Step 5: 跑测试 + 提交**

```bash
python3 -m pytest match_test.py ingest_daemon_test.py -v   # PASS
git add ingest_daemon.py match.py match_test.py
git commit -m "feat(ingest_daemon): Layer2 DOF 官方源轮询(复用 dof_recent)"
```

---

## Task 7: 调度循环 + systemd 服务

**Files:**
- Modify: `ingest_daemon.py`(`main()` 调度循环)
- Create: `intel-ingest.service`
- Modify: `deploy.sh`
- Test: `ingest_daemon_test.py`(追加调度间隔判定的纯函数测试)

- [ ] **Step 1: 写失败测试** — 纯函数 `_due(last, interval, now)` 判定该层是否到点

```python
def test_due():
    import ingest_daemon
    assert ingest_daemon._due(0, 1200, 1500) is True       # 超过间隔
    assert ingest_daemon._due(1000, 1200, 1500) is False   # 未到
```

- [ ] **Step 2: 跑测试确认失败** — FAIL(`AttributeError: _due`)

- [ ] **Step 3: 实现调度** — `ingest_daemon.py`

```python
def _due(last, interval, now):
    return (now - last) >= interval

RSS_INTERVAL = 1200       # 20min
OFFICIAL_INTERVAL = 3600  # 1h

def main(tick=60):
    """调度循环: 各层按间隔串行触发。时间由外部 time 提供, 便于测试可注入。"""
    last = {"rss": 0.0, "official": 0.0}
    print("[ingest_daemon] 启动: RSS 20min / 官方 1h")
    while True:
        now = time.time()
        try:
            if _due(last["rss"], RSS_INTERVAL, now):
                layer_rss(); last["rss"] = time.time()
            if _due(last["official"], OFFICIAL_INTERVAL, now):
                layer_official(); last["official"] = time.time()
        except Exception as e:
            print(f"[ingest_daemon] tick err: {e}")
        time.sleep(tick)

if __name__ == "__main__":
    main()
```

- [ ] **Step 4: systemd 单元** — `intel-ingest.service`

```ini
[Unit]
Description=Intel Realtime Ingest (RSS + official polling)
After=network-online.target

[Service]
WorkingDirectory=/root/intel-engine
# -u: 关闭块缓冲, 日志实时落 journald(与 intel-web 一致)
ExecStart=/usr/bin/python3 -u /root/intel-engine/ingest_daemon.py
Restart=always
RestartSec=15
SyslogIdentifier=intel-ingest

[Install]
WantedBy=multi-user.target
```

- [ ] **Step 5: deploy.sh 同步单元** — 在现有 intel-web 同步块后追加

```bash
if [ -f intel-ingest.service ] && ! cmp -s intel-ingest.service /etc/systemd/system/intel-ingest.service; then
  cp intel-ingest.service /etc/systemd/system/intel-ingest.service
  systemctl daemon-reload; systemctl enable intel-ingest >/dev/null 2>&1
  echo "  intel-ingest 单元已更新"
fi
systemctl restart intel-ingest
```

- [ ] **Step 6: 跑测试 + 提交**

```bash
python3 -m pytest ingest_daemon_test.py -v     # PASS
git add ingest_daemon.py intel-ingest.service deploy.sh ingest_daemon_test.py
git commit -m "feat(ingest_daemon): 调度循环 + intel-ingest systemd 服务"
```

---

## Task 8: 端到端验证(生产 e2e,部署后)

**Files:** 无(验证脚本临时,验证后清理)

- [ ] **Step 1: 部署** — `ssh vps 'cd /root/intel-engine && bash deploy.sh'`;确认 `systemctl is-active intel-ingest` = active、`systemctl is-active intel-web` = active。
- [ ] **Step 2: 喂源** — 建一个 e2e LED 订阅(走 populate → 持久化锚点 + monitored_sources)。确认 `monitored_sources` 有 rss_url 行、subs 有 prod_emb/queries。
- [ ] **Step 3: 触发 Layer1** — `ssh vps 'cd /root/intel-engine && python3 -c "import ingest_daemon; ingest_daemon.layer_rss()"'`;观察 journald `journalctl -u intel-ingest`(若走服务)或 stdout:路由命中数 > 0。
- [ ] **Step 4: 核对** — 该 e2e 订阅 `/api/dashboard` intel 条数随 RSS 增量增长;新条目分组无他品类(鞋类)混入。
- [ ] **Step 5: 清理** — `DELETE FROM subs/sub_items WHERE` e2e;确认 `exists=False`。**绝不** `rm` 任何 db。
- [ ] **Step 6: 提交(若有微调)**

---

## 风险与决策记录

- **跨进程写争用**:daemon + web 两进程写 radar.db/subs.db,靠 WAL + busy_timeout=30000 兜底;daemon 各层**串行**、单条 ingest,写量小。若 journald 出现 `database is locked`,提高 busy_timeout 或给 daemon 写加退避重试。见 [[radar-db-lock-contention]]。
- **成本**:classify 仅对**新**条目(item_id 去重),随新内容速率而非全量;match 用 cosine(无 LLM)。Layer1 每 20min 抓 ~16 feeds,绝大多数轮次无新条目→近零成本。
- **DOF 实时性**:`dof_recent` 逐日抓索引+正文,较重;Layer2 限近 2 天 + 1h 间隔。全量历史靠 Layer3(每日 timer)。
- **Layer 3**:不新建,沿用 `intel-refresh.timer`(每日 refresh_all)。Task 1/2 让它顺带刷新订阅锚点与 monitored_sources。可把该 timer 频率维持每日(发现新源用)。
- **RSS 覆盖**:实测仅 ~1/3 信源有 RSS(官方源多无),故 Layer1+Layer2 必须并存;低价值 self/local 的 RSS 噪声由 classify 闸门 + 相关性过滤拦截。
- **YAGNI**:不做 push/通知(本期边界);SAT 等其他无 RSS 官方源暂不单独轮询(DOF 是关税法令首发地,优先级最高),后续按需加。
