# Per-情报 用户解读 实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 把 so_what(关键事实)与象限从共享 `items` 下沉为 per-(用户×情报) 的 `sub_item_analysis`,并修复信源分层全是"地方"的两个机械 bug。

**Architecture:** 新增 `backends.interpret_items` 按订阅产品逐条生成 so_what+象限;`analysis` 缓存进 `subs.db` 新表 `sub_item_analysis`;`web.api_dashboard` 读取端覆盖(前端零改动);顺带修 `ensure_summary` 覆盖标签 + 守护漏写可信度 + 读时域名兜底。

**Tech Stack:** Python 3 / sqlite3 / pytest 8 / 本地 Ollama(经 backends.ask_json)。运行测试:`python3 -m pytest <file>::<test> -v`。

参考 spec:`docs/superpowers/specs/2026-06-20-per-user-item-analysis-design.md`。

## 文件结构
- `backends.py` — 新增 `interpret_items(product, items)` + `_INTERPRET` prompt + `_QUADS`。
- `engine.py` — `ensure_summary` 改为合并标签(保留 `可信度:`/`象限:`)。
- `analysis.py` — `_product_for_sub` / `get_item_analysis` / `build_item_analysis`,接入 `build`,扩展 `clear`。
- `ingest_daemon.py` — 透传信源 tier,`_raw_from_classified` 写 `可信度:` 标签。
- `web.py` — `_tier_zh_for_source` + `api_dashboard` 读取端覆盖(so_what/quadrant/tier 兜底)。
- 测试:`backends_test.py`(新)、`engine_test.py`(新)、`analysis_test.py`(新)、`ingest_daemon_test.py`(追加)、`web_test.py`(新)。

---

### Task 1: `backends.interpret_items`

**Files:**
- Modify: `backends.py`(在 `correlate_items` 之后、`if __name__` 之前插入)
- Test: `backends_test.py`

- [ ] **Step 1: 写失败测试**

```python
# backends_test.py
import backends

def test_interpret_items_maps_seq_to_id(monkeypatch):
    items = [{"item_id": "aaa", "title": "T1", "summary": "S1"},
             {"item_id": "bbb", "title": "T2", "summary": "S2"}]
    monkeypatch.setattr(backends, "ask_json", lambda *a, **k: {"interpretations": [
        {"item": 2, "so_what": "对你重要", "quadrant": "重要紧急"},
        {"item": 1, "so_what": "弱相关", "quadrant": "乱写"},
        {"item": 9, "so_what": "越界", "quadrant": "重要紧急"}]})
    out = backends.interpret_items("墨西哥 鞋类", items)
    by = {r["item_id"]: r for r in out}
    assert set(by) == {"aaa", "bbb"}                       # 越界序号 9 被丢弃
    assert by["bbb"]["so_what"] == "对你重要" and by["bbb"]["quadrant"] == "重要紧急"
    assert by["aaa"]["quadrant"] == ""                     # 非法象限被剔除
```

- [ ] **Step 2: 跑测试确认失败**

Run: `python3 -m pytest backends_test.py::test_interpret_items_maps_seq_to_id -v`
Expected: FAIL(`AttributeError: module 'backends' has no attribute 'interpret_items'`)

- [ ] **Step 3: 实现**

在 `backends.py` `correlate_items`/`timeline_items` 段落后插入:

```python
_INTERPRET = ("你是跨境外贸情报分析师, 服务卖家「{product}」。下面是本批情报(序号 | 标题 —— 摘要)。\n"
    "逐条判断【对做{product}的卖家】:\n"
    "1. so_what: 1-2句, 这条对该产品的关键事实/动作含义; 用条件句(若…则建议…), 禁命令式断言; 关联弱就写\"与该产品关联弱\"。\n"
    "2. quadrant: 基于对该产品的【重要性×紧急性】, 从这4个里选1个: 重要紧急 / 重要不紧急 / 不重要紧急 / 不重要不紧急。\n"
    '只输出 JSON: {{"interpretations":[{{"item":序号, "so_what":"...", "quadrant":"重要紧急"}}]}}\n'
    "情报列表:\n{items}")

_QUADS = {"重要紧急", "重要不紧急", "不重要紧急", "不重要不紧急"}

def interpret_items(product, items):
    """per-(用户×情报)解读: items=[{title,summary,item_id,...}] -> [{item_id, so_what, quadrant}]。
    LLM 返回 1 起步序号; 翻译回稳定 item_id, 不受列表顺序影响。"""
    used = items[:40]
    lines = []
    for i, it in enumerate(used, 1):
        lines.append("[%d] %s —— %s" % (i, it.get("title", ""), (it.get("summary") or "")[:220]))
    out = ask_json(_INTERPRET.format(product=product, items="\n".join(lines))) or {}
    res = []
    for r in (out.get("interpretations") or []):
        n = r.get("item")
        if not isinstance(n, int) or not (1 <= n <= len(used)):
            continue
        iid = used[n - 1].get("item_id")
        if not iid:
            continue
        q = r.get("quadrant") or ""
        res.append({"item_id": iid, "so_what": (r.get("so_what") or "").strip(),
                    "quadrant": q if q in _QUADS else ""})
    return res
```

- [ ] **Step 4: 跑测试确认通过**

Run: `python3 -m pytest backends_test.py::test_interpret_items_maps_seq_to_id -v`
Expected: PASS

- [ ] **Step 5: 提交**

```bash
git add backends.py backends_test.py
git commit -m "feat(backends): interpret_items 按产品逐条生成 so_what+象限"
```

---

### Task 2: `ensure_summary` 合并标签(修 Bug 2b)

**Files:**
- Modify: `engine.py:151-172`(`ensure_summary`)
- Test: `engine_test.py`

- [ ] **Step 1: 写失败测试**

```python
# engine_test.py
import engine, backends, sqlite3, json

def test_ensure_summary_preserves_cred_and_quad_tags(tmp_path, monkeypatch):
    db = str(tmp_path / "radar.db")
    c = sqlite3.connect(db); c.executescript(engine.ITEMS_SCHEMA)
    c.execute("INSERT INTO items(item_id,title,summary,tags,raw) VALUES(?,?,?,?,?)",
              ("x1", "旧标题", "", json.dumps(["关税", "可信度:官方", "象限:重要紧急"], ensure_ascii=False), "正文" * 50))
    c.commit()
    monkeypatch.setattr(backends, "summarize",
                        lambda *a, **k: {"summary_zh": "新摘要", "title_zh": "新标题", "category": "海关", "tags": ["RFC"]})
    engine.ensure_summary(c, "x1")
    tags = json.loads(c.execute("SELECT tags FROM items WHERE item_id='x1'").fetchone()[0])
    c.close()
    assert "可信度:官方" in tags and "象限:重要紧急" in tags     # 原标签保留
    assert "海关" in tags                                        # 新分类并入
```

- [ ] **Step 2: 跑测试确认失败**

Run: `python3 -m pytest engine_test.py::test_ensure_summary_preserves_cred_and_quad_tags -v`
Expected: FAIL(更新后 tags 丢失 `可信度:官方`/`象限:重要紧急`)

- [ ] **Step 3: 实现**

`engine.py` 内,把 SELECT 加上 `tags`,UPDATE 前合并保留前缀标签。

第 155 行 SELECT 改为(加 `tags`):

```python
    row = conn.execute("SELECT summary, raw, title, source_name, source_url, recency, tags FROM items WHERE item_id=?",
                       (item_id,)).fetchone()
    if not row:
        return ""
    summary, raw, title, sname, surl, rec, old_tags_json = row[0], row[1], row[2], row[3], row[4], row[5], row[6]
```

第 168-171 行(`cat = ...` 到 `UPDATE`)改为:

```python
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
```

- [ ] **Step 4: 跑测试确认通过**

Run: `python3 -m pytest engine_test.py::test_ensure_summary_preserves_cred_and_quad_tags -v`
Expected: PASS

- [ ] **Step 5: 提交**

```bash
git add engine.py engine_test.py
git commit -m "fix(engine): ensure_summary 合并保留可信度/象限标签,勿整列覆盖"
```

---

### Task 3: `analysis` per-item 读写 + 接入 build/clear

**Files:**
- Modify: `analysis.py`(import 行加 `interpret_items`;新增 3 函数;改 `build`/`clear`)
- Test: `analysis_test.py`

- [ ] **Step 1: 写失败测试**

```python
# analysis_test.py
import analysis, sqlite3, json

def _seed(subs_db, radar_db):
    s = sqlite3.connect(subs_db)
    s.execute("CREATE TABLE subs(sub_id TEXT PRIMARY KEY, channel TEXT, user_addr TEXT, query_text TEXT, products TEXT)")
    s.execute("INSERT INTO subs VALUES('s1','email','u@x','墨西哥 鞋类', ?)", (json.dumps(["鞋类"], ensure_ascii=False),))
    s.execute("CREATE TABLE sub_items(sub_id TEXT, item_id TEXT, ts REAL, PRIMARY KEY(sub_id,item_id))")
    s.execute("INSERT INTO sub_items VALUES('s1','i1',0)")
    s.execute("INSERT INTO sub_items VALUES('s1','i2',0)")
    s.commit(); s.close()
    r = sqlite3.connect(radar_db)
    r.execute("CREATE TABLE items(item_id TEXT PRIMARY KEY, title TEXT, summary TEXT, recency TEXT, source_name TEXT, so_what TEXT, tags TEXT)")
    r.execute("INSERT INTO items(item_id,title,summary) VALUES('i1','T1','S1')")
    r.execute("INSERT INTO items(item_id,title,summary) VALUES('i2','T2','S2')")
    r.commit(); r.close()

def test_build_item_analysis_writes_and_is_incremental(tmp_path, monkeypatch):
    subs_db = str(tmp_path / "subs.db"); radar_db = str(tmp_path / "radar.db")
    _seed(subs_db, radar_db)
    monkeypatch.setattr(analysis, "SUBS", subs_db)
    monkeypatch.setattr(analysis, "RADAR", radar_db)
    calls = []
    def fake_interpret(product, items):
        assert product == "鞋类"                                    # 取自 subs.products
        calls.append([it["item_id"] for it in items])
        return [{"item_id": it["item_id"], "so_what": "sw-" + it["item_id"], "quadrant": "重要紧急"} for it in items]
    monkeypatch.setattr(analysis, "interpret_items", fake_interpret)
    analysis.build_item_analysis("s1")
    ana = analysis.get_item_analysis("s1")
    assert ana["i1"]["so_what"] == "sw-i1" and ana["i2"]["quadrant"] == "重要紧急"
    assert len(calls) == 1 and set(calls[0]) == {"i1", "i2"}
    analysis.build_item_analysis("s1")                              # 第二次: 无新条目
    assert len(calls) == 1                                          # 增量, 不再调用
```

- [ ] **Step 2: 跑测试确认失败**

Run: `python3 -m pytest analysis_test.py::test_build_item_analysis_writes_and_is_incremental -v`
Expected: FAIL(`module 'analysis' has no attribute 'build_item_analysis'`)

- [ ] **Step 3: 实现**

`analysis.py` 第 7 行 import 改为:

```python
from backends import correlate_items, timeline_items, interpret_items
```

在 `_save` / `clear` 附近新增:

```python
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
    c = sqlite3.connect(SUBS, timeout=15)
    c.execute(ITEM_ANALYSIS_SCHEMA)
    now = time.time()
    for r in res:
        c.execute("INSERT OR REPLACE INTO sub_item_analysis VALUES(?,?,?,?,?)",
                  (sub_id, r["item_id"], r.get("so_what", ""), r.get("quadrant", ""), now))
    c.commit(); c.close()
```

`build(sub_id, topic)` 在早返回**之前**插入调用:

```python
def build(sub_id, topic):
    """生成并缓存 correlation + timeline + 每条 per-用户解读(均幂等; 已缓存则跳过)。"""
    items = [it for it in _items_for_sub(sub_id) if it.get("summary")]
    build_item_analysis(sub_id)        # 单条也要 so_what, 不受 <2 限制
    if len(items) < 2:
        return
    ...                                # 其余 correlation/timeline 不变
```

`clear(sub_id)` 加一行 DELETE:

```python
def clear(sub_id):
    c = sqlite3.connect(SUBS, timeout=15)
    try:
        c.execute("DELETE FROM sub_analysis WHERE sub_id=?", (sub_id,))
        c.execute("DELETE FROM sub_item_analysis WHERE sub_id=?", (sub_id,))
        c.commit()
    except Exception:
        pass
    c.close()
```

- [ ] **Step 4: 跑测试确认通过**

Run: `python3 -m pytest analysis_test.py::test_build_item_analysis_writes_and_is_incremental -v`
Expected: PASS

- [ ] **Step 5: 提交**

```bash
git add analysis.py analysis_test.py
git commit -m "feat(analysis): sub_item_analysis per-用户 so_what+象限 缓存"
```

---

### Task 4: 守护补 `可信度:` 标签(修 Bug 2a)

**Files:**
- Modify: `ingest_daemon.py`(import `_TIER_ZH`;`_raw_from_classified`;`layer_rss`/`layer_official` 透传 tier)
- Test: `ingest_daemon_test.py`(追加)

- [ ] **Step 1: 写失败测试**(追加到 `ingest_daemon_test.py`)

```python
def test_raw_from_classified_adds_credibility_tag():
    import ingest_daemon
    it = {"tier": "official", "title": "T", "url": "http://x", "source_name": "DOF"}
    cls = {"category": "关税", "title_zh": "关税新规", "importance": "high", "urgency": "high", "scope": "vertical"}
    raw = ingest_daemon._raw_from_classified(it, cls)
    assert "可信度:官方" in raw["tags"]
    assert "象限:重要紧急" in raw["tags"]

def test_raw_from_classified_no_tier_skips_cred():
    import ingest_daemon
    it = {"title": "T", "url": "http://x"}
    cls = {"category": "关税", "title_zh": "x", "importance": "low", "urgency": "low", "scope": "vertical"}
    raw = ingest_daemon._raw_from_classified(it, cls)
    assert not any(t.startswith("可信度:") for t in raw["tags"])
```

- [ ] **Step 2: 跑测试确认失败**

Run: `python3 -m pytest ingest_daemon_test.py::test_raw_from_classified_adds_credibility_tag -v`
Expected: FAIL(tags 无 `可信度:官方`)

- [ ] **Step 3: 实现**

`ingest_daemon.py` 第 18 行 import 改为:

```python
from pipeline import _quad_tag, _TIER_ZH
```

`_raw_from_classified`(28-34 行)改为:

```python
def _raw_from_classified(it, cls):
    cat = cls["category"]
    tier_zh = _TIER_ZH.get(it.get("tier"), "")
    cred = ("可信度:" + tier_zh) if tier_zh else ""
    tags = [t for t in [cat, cred, _quad_tag(cls)] if t]
    return {"title_zh": cls["title_zh"] or it.get("title", ""), "summary_zh": "", "so_what": "",
            "region": it.get("region") or "全球", "tags": tags, "scope": cls.get("scope", "vertical"),
            "source_name": it.get("source_name", ""), "source_url": it.get("url") or it.get("source_url", ""),
            "recency": it.get("date", ""), "raw_body": (it.get("_body") or it.get("body") or "")[:6000]}
```

`layer_official`(DOF)循环里补 tier(第 72-73 行附近):

```python
    for h in hits:
        h["region"] = "墨西哥"                           # DOF=墨西哥官方
        h["tier"] = "official"
```

`layer_rss` 解析条目时透传 feed 的 tier(第 88-90 行附近):

```python
        for it in items:
            it["region"] = f.get("region") or ""
            it.setdefault("source_name", f.get("name", ""))
            it["tier"] = f.get("tier") or ""
```

- [ ] **Step 4: 跑测试确认通过**

Run: `python3 -m pytest ingest_daemon_test.py -v -k raw_from_classified`
Expected: PASS(两个新测试)

- [ ] **Step 5: 提交**

```bash
git add ingest_daemon.py ingest_daemon_test.py
git commit -m "fix(ingest_daemon): 入库写可信度标签(DOF=官方/RSS取信源tier)"
```

---

### Task 5: `web._tier_zh_for_source` + `api_dashboard` 读取覆盖

**Files:**
- Modify: `web.py`(新增 `_EN_ZH`/`_tier_zh_for_source`;改 `api_dashboard` 的 intel 构造)
- Test: `web_test.py`

- [ ] **Step 1: 写失败测试**

```python
# web_test.py
import web, sqlite3

def test_tier_zh_for_source(tmp_path, monkeypatch):
    db = str(tmp_path / "subs.db")
    c = sqlite3.connect(db)
    c.execute("CREATE TABLE monitored_sources(domain TEXT PRIMARY KEY, name TEXT, tier TEXT, "
              "region TEXT, rss_url TEXT, alive INTEGER, last_seen REAL)")
    c.execute("INSERT INTO monitored_sources(domain,tier) VALUES('eleconomista.com.mx','authority')")
    c.commit(); c.close()
    monkeypatch.setattr(web, "SUBS_DB", db)
    assert web._tier_zh_for_source("https://www.dof.gob.mx/nota.php?x=1") == "官方"   # gov 启发式
    assert web._tier_zh_for_source("https://www.eleconomista.com.mx/n/1") == "权威"  # 域名命中
    assert web._tier_zh_for_source("https://unknown-blog.com/a") == ""              # 未知 -> 空(上层默认地方)
```

- [ ] **Step 2: 跑测试确认失败**

Run: `python3 -m pytest web_test.py::test_tier_zh_for_source -v`
Expected: FAIL(`module 'web' has no attribute '_tier_zh_for_source'`)

- [ ] **Step 3: 实现**

`web.py` 在 `_TIER_NUM`/`_NUM_EN`(557-558 行)附近新增:

```python
_EN_ZH = {"official": "官方", "authority": "权威", "local": "地方", "self": "自媒体"}

def _tier_zh_for_source(source_url):
    """无 可信度: 标签时按域名兜底信源分层: gov 启发式 + monitored_sources 查表; 未知返回 ''。"""
    if not source_url:
        return ""
    dom = urllib.parse.urlparse(source_url).netloc.lower()
    if dom.startswith("www."):
        dom = dom[4:]
    if dom.endswith(".gob.mx") or dom.endswith(".gov"):
        return "官方"
    try:
        c = sdb()
        row = c.execute("SELECT tier FROM monitored_sources WHERE domain=?", (dom,)).fetchone()
        c.close()
    except Exception:
        return ""
    return _EN_ZH.get(row["tier"], "") if row and row["tier"] else ""
```

`api_dashboard` 的 intel 构造(627-640 行)改为:先取 `ana`,tier/quadrant/fact 三处接入:

```python
    ana = analysis.get_item_analysis(sub_id)
    conn = db(); intel = []
    for i, iid in enumerate(item_ids[:40]):
        r = conn.execute("SELECT item_id,title,summary,so_what,region,tags,source_name,source_url,recency FROM items WHERE item_id=?", (iid,)).fetchone()
        if not r:
            continue
        tags = json.loads(r["tags"]) if r["tags"] else []
        cred_zh = _tier_zh_from_tags(tags) or _tier_zh_for_source(r["source_url"])
        tnum = _TIER_NUM.get(cred_zh, 2)
        per = ana.get(iid) or {}
        intel.append({
            "id": r["item_id"], "cat": _cat_from_tags(tags) or "情报", "tier": tnum,
            "quadrant": per.get("quadrant") or _quadrant_from_tags(tags),
            "ageLabel": r["recency"] or "", "ageDays": i, "isNew": i < 3,
            "title": r["title"] or "", "fact": per.get("so_what") or "",
            "summary": (r["summary"] or "") if paid else "", "source": r["source_name"] or "", "url": r["source_url"] or "",
        })
    conn.close()
```

- [ ] **Step 4: 跑测试确认通过**

Run: `python3 -m pytest web_test.py::test_tier_zh_for_source -v`
Expected: PASS

- [ ] **Step 5: 全量回归 + 提交**

Run: `python3 -m pytest backends_test.py engine_test.py analysis_test.py ingest_daemon_test.py web_test.py -v`
Expected: 全 PASS

```bash
git add web.py web_test.py
git commit -m "feat(web): api_dashboard 读 per-用户 so_what/象限 + 信源分层域名兜底"
```

---

## Self-Review 记录
- 覆盖 spec 全部:新表(T3)、interpret_items(T1)、读取覆盖(T5)、Bug 2a(T4)、Bug 2b(T2)、Bug 2c(T5)、单条不受≥2限制(T3 build 早返回前调用)、clear 失效(T3)。
- 类型一致:`interpret_items` 返回 `{item_id,so_what,quadrant}`(T1)= `build_item_analysis` 消费(T3)= `get_item_analysis` 返回 `{item_id:{so_what,quadrant}}`(T3)= `api_dashboard` 读 `per.get("so_what")/per.get("quadrant")`(T5)。象限 4 值与前端 `Quadrant` / `_quadrant_from_tags` 一致。
- 前端零改动:JSON 形状 `intel[].fact`/`intel[].quadrant`/`intel[].tier` 不变。
- 无占位:每步含完整代码与运行命令。
