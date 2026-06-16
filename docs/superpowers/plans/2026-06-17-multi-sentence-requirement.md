# 多句累积需求 + LLM 自定圈数图 + Dashboard 单按钮 —— 实现计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 把"需求"从单句覆盖升级为多句累积可删,关键词图改为 LLM 自定圈数 + 前端逐圈可读性适配的融合大图,进分析页登录前置,Dashboard 内联编辑收成一个按钮。

**Architecture:** 后端 `subs` 加 `sentences` 列(唯一真相源,`query_text` 派生);`analyze_demand` 改返回变长 `rings`+`blindspots`;`populate_sub` 逐句发现+合并抓取;新增轻量 `/api/requirements` 供回填。前端把图数据/布局逻辑抽到纯模块 `src/lib/radar.ts`(merge / buildGraph / 逐圈可读性 layout),`CustomizePage` 改成多句管理面 + 圈结构渲染,`LoginPage` 只收邮箱,`Dashboard` 换单按钮。

**Tech Stack:** Python stdlib + SQLite(后端,pytest 8.4.2 做单测);React 19 + Vite + Tailwind v4 + Motion(前端,无测试框架 → 用 `tsc -b` 类型检查 + `vite build` + 运行时 curl/页面冒烟验证)。

**测试策略说明(重要):** 后端纯逻辑/SQLite 往返用 pytest 真 TDD(测试文件 `multi_sentence_test.py`,与现有 `timing_test.py` 同根目录同命名风格)。前端仓库无测试运行器(`package.json` 只有 vite/eslint/tsc),不引入 vitest(匹配既有约定);前端任务验证 = `npx tsc -b`(类型零错)+ `npm run build` + 运行时冒烟。涉及外部 API(DeepSeek `ask_tool`、SiliconFlow `embed`、Tavily `discover_sources`)的后端函数,测可单元化的纯/DB 部分,用 monkeypatch 隔离网络。

**部署协同提醒:** `analyze_demand` 改 rings 后,旧前端的 `buildGraphFromAI`(读 refine/relate/hidden)会失效,故后端与前端**须同窗口部署**(后端 `git pull` + `systemctl restart intel-web`;前端 `npm run build` + `oss sync`)。计划只做实现与本地冒烟;真正上线由用户按 `deploy-vps` 流程执行。

---

## 文件结构

后端(改):
- `web.py` — `_ensure_schema` 加列;`save_sub`/`find_sub` 带 sentences;`POST /subscribe` 读 sentences(抽纯函数 `_parse_sentences`);新增 `api_requirements` + `GET /api/requirements` 路由;`_topic_from_sentences` + `api_dashboard` topic。
- `backends.py` — `_ANALYZE`/`_ANALYZE_SCHEMA`/`analyze_demand` 重写为圈结构。
- `pipeline.py` — `_merge_discoveries` 纯函数 + `populate_sub` 逐句循环。

前端(新增/改):
- `src/lib/radar.ts` —(新)纯模块:类型 `AIData`/`AIGroup`/`Graph`/`PlacedNode`,`mergeAnalyses`/`buildGraph`/`layoutGraph`。
- `src/lib/api.ts` — `subscribe(email, sentences[], region?)` 改签名 + 新增 `fetchRequirements`。
- `src/pages/LoginPage.tsx` — 只收邮箱 → 跳 `/customize`。
- `src/pages/Dashboard.tsx` — `ManageAside` → 单按钮。
- `src/pages/CustomizePage.tsx` — 多句管理面 + 圈结构渲染 + 登录守卫 + 保存直连 subscribe。
- `src/components/ManageAside.tsx` — 不再被引用(保留文件,删引用)。

测试(新):
- `multi_sentence_test.py` — 后端 pytest。

---

## 后端阶段

### Task 1: `subs.sentences` 列迁移

**Files:**
- Modify: `web.py:26-45`(`_ensure_schema`)
- Test: `multi_sentence_test.py`

- [ ] **Step 1: 写失败测试**

`multi_sentence_test.py`:
```python
import sqlite3
import web

def test_subs_has_sentences_column(monkeypatch, tmp_path):
    monkeypatch.setattr(web, "DB", str(tmp_path / "radar.db"))
    monkeypatch.setattr(web, "SUBS_DB", str(tmp_path / "subs.db"))
    # 预建一张旧版 subs(无 sentences 列),验证迁移会补列
    c = sqlite3.connect(str(tmp_path / "subs.db"))
    c.execute("CREATE TABLE subs(sub_id TEXT PRIMARY KEY, channel TEXT, user_addr TEXT, query_text TEXT)")
    c.commit(); c.close()
    web._ensure_schema()
    c = sqlite3.connect(str(tmp_path / "subs.db"))
    cols = [r[1] for r in c.execute("PRAGMA table_info(subs)").fetchall()]
    c.close()
    assert "sentences" in cols
```

- [ ] **Step 2: 跑测试确认失败**

Run: `python3 -m pytest multi_sentence_test.py::test_subs_has_sentences_column -v`
Expected: FAIL(`assert "sentences" in cols` 为 False)

- [ ] **Step 3: 在 `_ensure_schema` 的 subs 加列列表里加 `sentences TEXT`**

`web.py:34`,把循环里的列元组扩成包含 sentences:
```python
        for col in ("status TEXT", "expanded TEXT", "expand_note TEXT", "last_crawl REAL", "sentences TEXT"):
```

- [ ] **Step 4: 跑测试确认通过**

Run: `python3 -m pytest multi_sentence_test.py::test_subs_has_sentences_column -v`
Expected: PASS

- [ ] **Step 5: 提交**

```bash
git add web.py multi_sentence_test.py
git commit -m "feat(subs): add sentences column migration"
```

---

### Task 2: `analyze_demand` 改圈结构(LLM 自定圈数)

**Files:**
- Modify: `backends.py:151-217`(`_ANALYZE` / `_ANALYZE_SCHEMA` / `analyze_demand`)
- Test: `multi_sentence_test.py`

- [ ] **Step 1: 写失败测试**

追加到 `multi_sentence_test.py`:
```python
import backends

def test_analyze_demand_ring_structure(monkeypatch):
    canned = {
        "roots": ["墨西哥", "鞋子", "墨西哥"],  # 含重复,验证去重
        "groups": [
            {"root": "墨西哥",
             "rings": [["DOF公报", "海关", "海关"], ["LIGIE税率", ""]],  # 含重复/空,验证清洗
             "blindspots": ["IMMEX"]},
            {"root": "鞋子", "rings": [["鞋类"]], "blindspots": []},
            {"root": "", "rings": [["x"]], "blindspots": []},  # 空 root,验证丢弃
        ],
    }
    monkeypatch.setattr(backends, "ask_tool", lambda *a, **k: canned)
    out = backends.analyze_demand("我想做墨西哥的鞋子市场")
    assert out["roots"] == ["墨西哥", "鞋子"]
    assert len(out["groups"]) == 2
    g0 = out["groups"][0]
    assert g0["root"] == "墨西哥"
    assert g0["rings"] == [["DOF公报", "海关"], ["LIGIE税率"]]   # 去重 + 去空
    assert g0["blindspots"] == ["IMMEX"]
    assert len(out["groups"][1]["rings"]) == 1                  # 圈数可变,LLM 决定

def test_analyze_demand_empty(monkeypatch):
    monkeypatch.setattr(backends, "ask_tool", lambda *a, **k: {})
    out = backends.analyze_demand("随便")
    assert out == {"roots": [], "groups": []}
```

- [ ] **Step 2: 跑测试确认失败**

Run: `python3 -m pytest multi_sentence_test.py -k analyze_demand -v`
Expected: FAIL(当前返回 refine/relate/hidden,无 rings/blindspots)

- [ ] **Step 3: 重写 `_ANALYZE` / `_ANALYZE_SCHEMA` / `analyze_demand`**

替换 `backends.py:151-217`:
```python
# ========== 关键词分析页: 外贸需求 -> 中文关键词情报网络(自定圈数, function calling) ==========
_ANALYZE = ("你在帮中国跨境卖家做出海/外贸情报。用户描述想做的生意: {sentence}\n"
    "把它解析成一张关键词情报网络, 全部用【中文】(平台名/税则号/认证缩写可保留原文):\n"
    "- roots: 提取真正的【主题词】(品类/地区/业务实体), 去掉'我/想/做/的'这类口语虚词。\n"
    "- 对每个 root, 由内到外分成【若干圈】rings —— 圈数你按该词的信息纵深【自行决定】: "
    "简单的 1-2 圈, 复杂的 3 圈以上。每圈是一个该层关键词数组, 每词 2-8 字、具体、去重、"
    "能在该生意对应真实市场的新闻或官方渠道检索到。由内到外语义从'核心细化/规范说法'逐步过渡到"
    "'外围关联环节(关税/海关/认证/物流/支付/平台规则)'乃至'用户没想到但高相关的盲点'。\n"
    "- blindspots: 上面 rings 里出现过的词中, 属于'用户大概率没想到但高度相关'的盲点词子集。\n"
    "【关键】严格围绕用户输入的【目标地区/市场】展开 —— 用户提到哪个地区, 就只用那个地区的"
    "关税/认证/平台/渠道(例:中东=GCC/Halal/SASO,墨西哥=NOM/IMMEX/DOF,欧盟=CE/CBAM,美国=FDA/FCC);"
    "没提地区才按品类做地区中性展开。绝不掺入用户没提到的国家或地区。\n"
    "通过 build_keyword_network 函数返回结构化结果。")

_ANALYZE_SCHEMA = {
    "type": "object",
    "properties": {
        "roots": {
            "type": "array", "items": {"type": "string"},
            "description": "从需求提取的有效中文主题词(已去口语虚词)",
        },
        "groups": {
            "type": "array",
            "description": "每个 root 一组, 由内到外分若干圈",
            "items": {
                "type": "object",
                "properties": {
                    "root": {"type": "string", "description": "主题词, 须出现在 roots 中"},
                    "rings": {
                        "type": "array",
                        "description": "由内到外的若干圈, 圈数自行决定(简单1-2圈,复杂3+圈); 每圈是该层关键词数组",
                        "items": {"type": "array", "items": {"type": "string"}},
                    },
                    "blindspots": {
                        "type": "array", "items": {"type": "string"},
                        "description": "rings 中出现过的词里属于'没想到但高相关'的盲点词子集",
                    },
                },
                "required": ["root", "rings", "blindspots"],
            },
        },
    },
    "required": ["roots", "groups"],
}

def _clean_words(arr, n):
    out, seen = [], set()
    for x in (arr or []):
        if isinstance(x, str):
            x = x.strip()
            if x and x not in seen:
                seen.add(x); out.append(x)
    return out[:n]

def analyze_demand(sentence):
    """把外贸需求解析成关键词情报网络(自定圈数): roots + 每个 root 的 rings(变长) + blindspots。
    返回 {"roots":[...], "groups":[{"root","rings":[[...]],"blindspots":[...]}]}; 失败返回空结构。"""
    d = ask_tool(_ANALYZE.format(sentence=(sentence or "")[:200]),
                 "build_keyword_network", "构建外贸需求的关键词情报网络(自定圈数)", _ANALYZE_SCHEMA) or {}
    roots = _clean_words(d.get("roots"), 8)
    groups = []
    for g in (d.get("groups") or []):
        if not isinstance(g, dict):
            continue
        root = (g.get("root") or "").strip()
        if not root:
            continue
        rings = []
        for r in (g.get("rings") or []):
            cw = _clean_words(r, 6)
            if cw:
                rings.append(cw)
        groups.append({"root": root, "rings": rings, "blindspots": _clean_words(g.get("blindspots"), 8)})
    return {"roots": roots, "groups": groups}
```

- [ ] **Step 4: 跑测试确认通过**

Run: `python3 -m pytest multi_sentence_test.py -k analyze_demand -v`
Expected: PASS(两条)

- [ ] **Step 5: 提交**

```bash
git add backends.py multi_sentence_test.py
git commit -m "feat(analyze): variable-ring keyword network, LLM decides ring count"
```

---

### Task 3: `save_sub` / `find_sub` 带 sentences

**Files:**
- Modify: `web.py:98-118`(`find_sub` / `save_sub`)
- Test: `multi_sentence_test.py`

- [ ] **Step 1: 写失败测试**

追加:
```python
def test_save_and_find_sub_sentences(monkeypatch, tmp_path):
    monkeypatch.setattr(web, "DB", str(tmp_path / "radar.db"))
    monkeypatch.setattr(web, "SUBS_DB", str(tmp_path / "subs.db"))
    monkeypatch.setattr(web, "embed", lambda t: [0.1, 0.2, 0.3])
    sents = ["我想做墨西哥的鞋子市场", "还想看美国的关税政策"]
    web.save_sub("u@x.com", "", sents)
    row = web.find_sub("u@x.com")
    import json
    assert json.loads(row["sentences"]) == sents
    assert row["query_text"] == "\n".join(sents)   # query_text 为派生拼接
```

- [ ] **Step 2: 跑测试确认失败**

Run: `python3 -m pytest multi_sentence_test.py::test_save_and_find_sub_sentences -v`
Expected: FAIL(`save_sub` 签名是 keywords_text,且 `find_sub` 不选 sentences → KeyError/TypeError)

- [ ] **Step 3: 改 `find_sub` 与 `save_sub`**

`web.py:98-102` `find_sub` 的 SELECT 加 `sentences`:
```python
def find_sub(email):
    try:
        c = sdb(); r = c.execute("SELECT regions,keywords,query_text,emb,status,expanded,expand_note,sentences FROM subs WHERE channel='email' AND user_addr=?", (email,)).fetchone(); c.close(); return r
    except Exception:
        return None
```

`web.py:111-118` 整体替换 `save_sub`:
```python
def save_sub(email, region, sentences):
    """sentences: list[str](去空白去重,无上限)。query_text=换行拼接(派生),供 embed/topic/抓取。"""
    sentences = _clean_sentences(sentences)
    query_text = "\n".join(sentences); emb = embed(query_text)
    sid = hashlib.md5(f"email:{email}".encode()).hexdigest()[:12]
    c = sdb()
    c.execute("CREATE TABLE IF NOT EXISTS subs(sub_id TEXT PRIMARY KEY, channel TEXT, user_addr TEXT, regions TEXT, keywords TEXT, query_text TEXT, emb TEXT, status TEXT, expanded TEXT, expand_note TEXT, last_crawl REAL, sentences TEXT, UNIQUE(channel,user_addr))")
    c.execute("INSERT OR REPLACE INTO subs(sub_id,channel,user_addr,regions,keywords,query_text,emb,status,expanded,expand_note,last_crawl,sentences) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
              (sid, "email", email, json.dumps([region], ensure_ascii=False), json.dumps(query_text.split(), ensure_ascii=False), query_text, json.dumps(emb), "pending", "", "", None, json.dumps(sentences, ensure_ascii=False)))
    c.commit(); c.close()
```

在 `find_sub` 之前(`web.py:98` 上方)加纯助手 `_clean_sentences`:
```python
def _clean_sentences(sentences):
    out, seen = [], set()
    for s in (sentences or []):
        if isinstance(s, str):
            s = s.strip()
            if s and s not in seen:
                seen.add(s); out.append(s)
    return out
```

- [ ] **Step 4: 跑测试确认通过**

Run: `python3 -m pytest multi_sentence_test.py::test_save_and_find_sub_sentences -v`
Expected: PASS

- [ ] **Step 5: 提交**

```bash
git add web.py multi_sentence_test.py
git commit -m "feat(subs): save/find sub with sentences list"
```

---

### Task 4: `POST /subscribe` 读 sentences(向后兼容 keywords)

**Files:**
- Modify: `web.py:660-672`(`do_POST` 的 `/subscribe` 分支)
- Test: `multi_sentence_test.py`

- [ ] **Step 1: 写失败测试(测纯解析函数)**

追加:
```python
def test_parse_sentences():
    # 新前端: sentences 换行分隔
    d = {"sentences": ["墨西哥鞋子\n美国关税\n  \n墨西哥鞋子"]}
    assert web._parse_sentences(d) == ["墨西哥鞋子", "美国关税"]
    # 向后兼容: 只有旧的单 keywords
    d2 = {"keywords": ["鞋类 关税 进口"]}
    assert web._parse_sentences(d2) == ["鞋类 关税 进口"]
    # 都没有
    assert web._parse_sentences({}) == []
```

- [ ] **Step 2: 跑测试确认失败**

Run: `python3 -m pytest multi_sentence_test.py::test_parse_sentences -v`
Expected: FAIL(`web._parse_sentences` 未定义)

- [ ] **Step 3: 加 `_parse_sentences` 并改 `/subscribe` 分支**

在 `_clean_sentences` 之后加:
```python
def _parse_sentences(form):
    """从 POST 表单(parse_qs 结果, 值为列表)取句子列表。新: sentences(换行分隔); 回退: keywords。"""
    raw = (form.get("sentences", [""])[0] or "").strip()
    if raw:
        return _clean_sentences(raw.split("\n"))
    return _clean_sentences([(form.get("keywords", [""])[0] or "").strip()])
```

替换 `web.py:660-672` 的 `/subscribe` 分支:
```python
    def do_POST(self):
        if self.path == "/subscribe":
            ln = int(self.headers.get("Content-Length", 0)); d = urllib.parse.parse_qs(self.rfile.read(ln).decode("utf-8"))
            email = d.get("email", [""])[0].strip(); region = d.get("region", [""])[0].strip()
            sentences = _parse_sentences(d)
            if not (email and "@" in email and sentences):
                self._send(400, page("出错", "<section class=hero><h1>邮箱或需求无效</h1><a href=/ style='color:var(--accent)'>返回</a></section>")); return
            try:
                save_sub(email, region, sentences)
                query_text = "\n".join(sentences)
                threading.Thread(target=populate_sub, args=(email, query_text), daemon=True).start()
            except Exception as e:
                self._send(500, page("出错", f"<section class=hero><h1>保存失败</h1><p>{html.escape(str(e)[:80])}</p></section>")); return
            self._send(200, "<!doctype html><meta charset=utf-8><meta http-equiv=refresh content='0;url=/dashboard?email=" + urllib.parse.quote(email) + "'>")
        else:
            self._send(404, "404")
```

- [ ] **Step 4: 跑测试确认通过**

Run: `python3 -m pytest multi_sentence_test.py::test_parse_sentences -v`
Expected: PASS

- [ ] **Step 5: 提交**

```bash
git add web.py multi_sentence_test.py
git commit -m "feat(subscribe): accept newline-joined sentences, keep keywords fallback"
```

---

### Task 5: `GET /api/requirements` 回填端点

**Files:**
- Modify: `web.py`(`api_dashboard` 之上加 `api_requirements`;`do_GET` 加路由)
- Test: `multi_sentence_test.py`

- [ ] **Step 1: 写失败测试**

追加:
```python
def test_api_requirements(monkeypatch, tmp_path):
    monkeypatch.setattr(web, "DB", str(tmp_path / "radar.db"))
    monkeypatch.setattr(web, "SUBS_DB", str(tmp_path / "subs.db"))
    monkeypatch.setattr(web, "embed", lambda t: [0.0])
    # 无订阅
    assert web.api_requirements("none@x.com") == {"exists": False, "sentences": [], "status": ""}
    # 有订阅
    web.save_sub("u@x.com", "", ["墨西哥鞋子", "美国关税"])
    out = web.api_requirements("u@x.com")
    assert out["exists"] is True
    assert out["sentences"] == ["墨西哥鞋子", "美国关税"]
    assert out["status"] == "pending"

def test_api_requirements_legacy_row(monkeypatch, tmp_path):
    # 旧行 sentences 为空 → 用 query_text 兜底成单元素列表
    monkeypatch.setattr(web, "SUBS_DB", str(tmp_path / "subs.db"))
    c = __import__("sqlite3").connect(str(tmp_path / "subs.db"))
    c.execute("CREATE TABLE subs(sub_id TEXT PRIMARY KEY, channel TEXT, user_addr TEXT, regions TEXT, keywords TEXT, query_text TEXT, emb TEXT, status TEXT, expanded TEXT, expand_note TEXT, last_crawl REAL, sentences TEXT, UNIQUE(channel,user_addr))")
    c.execute("INSERT INTO subs(sub_id,channel,user_addr,query_text,status) VALUES('x','email','old@x.com','墨西哥 鞋子','ready')")
    c.commit(); c.close()
    out = web.api_requirements("old@x.com")
    assert out["sentences"] == ["墨西哥 鞋子"]
```

- [ ] **Step 2: 跑测试确认失败**

Run: `python3 -m pytest multi_sentence_test.py -k api_requirements -v`
Expected: FAIL(`web.api_requirements` 未定义)

- [ ] **Step 3: 加 `api_requirements` + 路由**

在 `api_dashboard`(`web.py:500`)之上加:
```python
def api_requirements(email):
    """轻量: 该 email 订阅的句子列表 + 状态, 供定制页回填(不触发任何抓取/增益)。"""
    if not email or "@" not in email:
        return {"exists": False, "sentences": [], "status": ""}
    sub = find_sub(email)
    if not sub:
        return {"exists": False, "sentences": [], "status": ""}
    sentences = []
    if "sentences" in sub.keys() and sub["sentences"]:
        try:
            sentences = json.loads(sub["sentences"]) or []
        except Exception:
            sentences = []
    if not sentences and sub["query_text"]:
        sentences = [sub["query_text"]]   # 旧行兜底
    status = (sub["status"] if "status" in sub.keys() else "") or ""
    return {"exists": True, "sentences": sentences, "status": status}
```

`do_GET` 在 `/api/dashboard` 分支(`web.py:633-635`)之后加:
```python
        elif u.path == "/api/requirements":
            email = qs.get("email", [""])[0].strip()
            self._send(200, json.dumps(api_requirements(email), ensure_ascii=False), "application/json")
```

- [ ] **Step 4: 跑测试确认通过**

Run: `python3 -m pytest multi_sentence_test.py -k api_requirements -v`
Expected: PASS(两条)

- [ ] **Step 5: 提交**

```bash
git add web.py multi_sentence_test.py
git commit -m "feat(api): GET /api/requirements for sentence hydration"
```

---

### Task 6: `populate_sub` 逐句发现 + 合并

**Files:**
- Modify: `pipeline.py:99-128`(`populate_sub`),新增 `_merge_discoveries`
- Test: `multi_sentence_test.py`

- [ ] **Step 1: 写失败测试(纯合并函数)**

追加:
```python
import pipeline

def test_merge_discoveries():
    discs = [
        {"region": "墨西哥", "sources": [{"domain": "a.com", "name": "A"}],
         "candidates": [{"url": "http://a.com/1"}, {"url": "http://a.com/2"}]},
        {"region": "美国", "sources": [{"domain": "a.com", "name": "A2"}, {"domain": "b.com", "name": "B"}],
         "candidates": [{"url": "http://a.com/1"}, {"url": "http://b.com/9"}]},
        {"region": "墨西哥", "sources": [], "candidates": []},
    ]
    m = pipeline._merge_discoveries(discs)
    assert sorted(s["domain"] for s in m["sources"]) == ["a.com", "b.com"]      # domain 去重
    assert sorted(c["url"] for c in m["candidates"]) == ["http://a.com/1", "http://a.com/2", "http://b.com/9"]  # url 去重
    assert "墨西哥" in m["region"] and "美国" in m["region"]                      # region 并集
```

- [ ] **Step 2: 跑测试确认失败**

Run: `python3 -m pytest multi_sentence_test.py::test_merge_discoveries -v`
Expected: FAIL(`pipeline._merge_discoveries` 未定义)

- [ ] **Step 3: 加 `_merge_discoveries` 并改 `populate_sub`**

在 `populate_sub`(`pipeline.py:99`)之上加:
```python
def _merge_discoveries(discs):
    """逐句 discover_sources 的结果合并: sources 按 domain 去重, candidates 按 url 去重, region 取并集。"""
    sources, seen_dom = [], set()
    cands, seen_url = [], set()
    regions = []
    for d in discs:
        for s in (d.get("sources") or []):
            dom = s.get("domain")
            if dom and dom not in seen_dom:
                seen_dom.add(dom); sources.append(s)
        for c in (d.get("candidates") or []):
            url = c.get("url")
            if url and url not in seen_url:
                seen_url.add(url); cands.append(c)
        rg = (d.get("region") or "").strip()
        if rg and rg not in regions:
            regions.append(rg)
    return {"region": "/".join(regions), "sources": sources, "candidates": cands}
```

替换 `populate_sub` 体(`pipeline.py:99-128`),只改"发现"段为逐句合并,其余抓取/入库不变:
```python
def populate_sub(email, query_text):
    """后台任务: 对需求里【每一句】各做信源发现, 跨句合并去重 -> 对合并候选定向抓取 -> 入库。
    无发现源时回退老路径(墨西哥 Google News)。返回新入库条数。"""
    try:
        _set_status(email, "populating")
        sentences = [s for s in (query_text or "").split("\n") if s.strip()] or [query_text]
        discs = []
        for s in sentences:
            try:
                discs.append(discover_sources(s))
            except Exception:
                pass
        disc = _merge_discoveries(discs)
        sources = disc.get("sources", [])
        cands = disc.get("candidates", [])
        if sources and cands:                  # 主路径: AI 全网发现的信源
            proc, expanded = _process_disc, [s["name"] for s in sources]
            note = f"逐句发现 {len(sources)} 个「{disc.get('region') or '全球'}」信源"
        else:                                  # 回退: 关键词脑暴 + 墨西哥 Google News
            queries, note = expand_keywords(query_text)
            if not queries:
                queries = [query_text]
            cands = crawl_for_keywords(queries)
            proc, expanded = _process_candidate, queries
        with ThreadPoolExecutor(max_workers=6) as ex:
            results = list(ex.map(proc, cands))
        raws = [r for r in results if r]
        store = Store(RADAR, subs_path=SUBS)
        added = ingest_items(store, raws)
        _record_sub_items(email, raws)
        _set_status(email, "ready", expanded=expanded, note=note)
        print(f"[populate_sub] {email}: {note}, 候选 {len(cands)}, 有效 {len(raws)}, 入库 {added}")
        return added
    except Exception as e:
        _set_status(email, "error")
        print(f"[populate_sub] {email} err: {e}")
        return 0
```

- [ ] **Step 4: 跑测试确认通过**

Run: `python3 -m pytest multi_sentence_test.py::test_merge_discoveries -v`
Expected: PASS

- [ ] **Step 5: 提交**

```bash
git add pipeline.py multi_sentence_test.py
git commit -m "feat(populate): per-sentence discovery merged by domain/url"
```

---

### Task 7: `api_dashboard` topic 取首句

**Files:**
- Modify: `web.py:563`(`api_dashboard` 返回 dict 的 `topic`),新增 `_topic_from_sentences`
- Test: `multi_sentence_test.py`

- [ ] **Step 1: 写失败测试(纯函数)**

追加:
```python
def test_topic_from_sentences():
    assert web._topic_from_sentences([]) == ""
    assert web._topic_from_sentences(["墨西哥鞋子"]) == "墨西哥鞋子"
    assert web._topic_from_sentences(["墨西哥鞋子", "美国关税", "巴西新能源"]) == "墨西哥鞋子 等3条需求"
```

- [ ] **Step 2: 跑测试确认失败**

Run: `python3 -m pytest multi_sentence_test.py::test_topic_from_sentences -v`
Expected: FAIL(`web._topic_from_sentences` 未定义)

- [ ] **Step 3: 加 `_topic_from_sentences` 并在 `api_dashboard` 用它**

在 `api_requirements` 旁加:
```python
def _topic_from_sentences(sentences):
    if not sentences:
        return ""
    return sentences[0] if len(sentences) == 1 else f"{sentences[0]} 等{len(sentences)}条需求"
```

`api_dashboard`(`web.py:500` 内)在解析 `sub` 后、return 之前,算出 sentences 与 topic。在 `regions = json.loads(...)`(`web.py:508`)附近加:
```python
    sentences = json.loads(sub["sentences"]) if ("sentences" in sub.keys() and sub["sentences"]) else ([sub["query_text"]] if sub["query_text"] else [])
    topic = _topic_from_sentences(sentences) or sub["query_text"]
```
并把 return(`web.py:563`)里的 `"topic": sub["query_text"]` 改为 `"topic": topic`。

- [ ] **Step 4: 跑测试确认通过 + 全量后端测试**

Run: `python3 -m pytest multi_sentence_test.py -v`
Expected: 全部 PASS

- [ ] **Step 5: 提交**

```bash
git add web.py multi_sentence_test.py
git commit -m "feat(dashboard): topic from first sentence + count"
```

---

## 前端阶段 —— 纯模块

### Task 8: `src/lib/radar.ts`(merge / buildGraph / 逐圈可读性 layout)

**Files:**
- Create: `frontend/src/lib/radar.ts`

- [ ] **Step 1: 写完整模块**

`frontend/src/lib/radar.ts`:
```ts
/* 关键词情报网络的纯数据/布局核心:句子分析结果合并 → 圈结构图 → 逐圈可读性适配的像素布局。
 * 与 React/DOM 解耦,便于复用与类型检查。圈数由后端 LLM 决定(AIGroup.rings 变长)。 */

export interface AIGroup {
  root: string
  rings: string[][]    // 由内到外的若干圈,长度=圈数(LLM 决定)
  blindspots: string[] // rings 中属于盲点的词(amber)
}
export interface AIData {
  roots: string[]
  groups: AIGroup[]
}

export type NodeKind = 'root' | 'word' | 'blind'
export interface GraphNode {
  id: string
  label: string
  kind: NodeKind
  ring: number          // 0=根,1..K
  root: string
  rootIndex: number
  parentId: string | null  // 发射源 / 连线锚点
}
export interface GraphEdge {
  from: string
  to: string
  ring: number
  strength: number      // 1(弱)~3(强):内圈强、外圈弱
}
export interface Graph {
  nodes: GraphNode[]
  edges: GraphEdge[]
  roots: string[]
  mainRoot: string
  maxRing: number
}

/** 多句分析结果合并:根词去重(先出现保留)、同名根逐圈 union、盲点并集。无上限。 */
export function mergeAnalyses(list: (AIData | null | undefined)[]): AIData {
  const roots: string[] = []
  const byRoot = new Map<string, AIGroup>()
  const ensure = (root: string) => {
    if (!byRoot.has(root)) {
      byRoot.set(root, { root, rings: [], blindspots: [] })
      roots.push(root)
    }
    return byRoot.get(root) as AIGroup
  }
  for (const d of list) {
    if (!d) continue
    for (const g of d.groups || []) {
      const root = (g.root || '').trim()
      if (!root) continue
      const acc = ensure(root)
      ;(g.rings || []).forEach((ring, k) => {
        if (!acc.rings[k]) acc.rings[k] = []
        for (const w of ring || []) {
          const t = (w || '').trim()
          if (t && !acc.rings[k].includes(t)) acc.rings[k].push(t)
        }
      })
      for (const b of g.blindspots || []) {
        const t = (b || '').trim()
        if (t && !acc.blindspots.includes(t)) acc.blindspots.push(t)
      }
    }
    for (const r of d.roots || []) {
      const t = (r || '').trim()
      if (t) ensure(t)
    }
  }
  const groups = roots.map((r) => byRoot.get(r) as AIGroup)
  return { roots, groups }
}

/** 由合并后的 AIData 建圈结构图。每圈节点挂到上一层(round-robin),根之间相邻弱连。 */
export function buildGraph(data: AIData): Graph {
  const nodes: GraphNode[] = []
  const edges: GraphEdge[] = []
  const seen = new Set<string>()
  const groups = data.groups || []
  const add = (
    label: string, kind: NodeKind, ring: number, root: string, rootIndex: number, parentId: string | null,
  ): string | null => {
    const id = `${root}#${ring}#${label}`
    if (seen.has(id)) return null
    seen.add(id)
    nodes.push({ id, label, kind, ring, root, rootIndex, parentId })
    return id
  }
  let maxRing = 0
  groups.forEach((g, idx) => {
    const blind = new Set(g.blindspots || [])
    const rootId = add(g.root, 'root', 0, g.root, idx, null)
    let prevLayer: string[] = rootId ? [rootId] : []
    ;(g.rings || []).forEach((ring, ri) => {
      const ringIndex = ri + 1
      maxRing = Math.max(maxRing, ringIndex)
      const thisLayer: string[] = []
      ;(ring || []).forEach((label, wi) => {
        const kind: NodeKind = blind.has(label) ? 'blind' : 'word'
        const anchor = prevLayer.length ? prevLayer[wi % prevLayer.length] : rootId
        const id = add(label, kind, ringIndex, g.root, idx, anchor)
        if (id && anchor) {
          thisLayer.push(id)
          edges.push({ from: anchor, to: id, ring: ringIndex, strength: Math.max(1, 4 - ringIndex) })
        }
      })
      if (thisLayer.length) prevLayer = thisLayer
    })
  })
  const rootIds = nodes.filter((n) => n.kind === 'root').map((n) => n.id)
  for (let k = 0; k < rootIds.length - 1; k += 1) {
    edges.push({ from: rootIds[k], to: rootIds[k + 1], ring: 0, strength: 1 })
  }
  return { nodes, edges, roots: groups.map((g) => g.root), mainRoot: data.roots[0] || groups[0]?.root || '关键词', maxRing }
}

export interface PlacedNode {
  node: GraphNode
  x: number
  y: number
  originX: number   // 发射源(父节点位置)
  originY: number
  fontSize: number
  radius: number
  angle: number
}

/** 逐圈可读性适配的像素布局:半径按圈均分;每圈在扇区内按弦长容量均分,超容量折到子半径并缩字号。 */
export function layoutGraph(graph: Graph, dims: { w: number; h: number }): PlacedNode[] {
  const cx = dims.w / 2
  const cy = dims.h / 2
  const maxR = Math.max(120, Math.min(dims.w, dims.h) / 2 - 84)
  const rootCount = graph.roots.length || 1
  const innerR = rootCount <= 1 ? 0 : Math.max(58, maxR * 0.3)
  const maxRing = Math.max(1, graph.maxRing)
  const ringGap = (maxR - innerR) / maxRing
  const ringRadius = (ring: number) => (ring === 0 ? innerR : innerR + ring * ringGap)
  const baseAngle = (idx: number) =>
    rootCount === 1 ? -Math.PI / 2 : (idx / rootCount) * Math.PI * 2 - Math.PI / 2
  const sectorSpan = rootCount === 1 ? Math.PI * 2 : (Math.PI * 2 / rootCount) * 0.82
  const fontForRing = (ring: number) => (ring === 0 ? 13.5 : Math.max(11, 13 - (ring - 1) * 0.6))
  const minChord = 78 // 标签最小占位(px)

  const placed: PlacedNode[] = []
  const rootPos = new Map<number, { x: number; y: number }>()

  graph.nodes
    .filter((n) => n.kind === 'root')
    .forEach((n) => {
      const ang = baseAngle(n.rootIndex)
      const r = ringRadius(0)
      const x = cx + r * Math.cos(ang)
      const y = cy + r * Math.sin(ang)
      rootPos.set(n.rootIndex, { x, y })
      placed.push({ node: n, x, y, originX: x, originY: y, fontSize: fontForRing(0), radius: r, angle: ang })
    })

  const byRing = new Map<string, GraphNode[]>()
  graph.nodes
    .filter((n) => n.kind !== 'root')
    .forEach((n) => {
      const key = `${n.rootIndex}|${n.ring}`
      if (!byRing.has(key)) byRing.set(key, [])
      ;(byRing.get(key) as GraphNode[]).push(n)
    })

  byRing.forEach((listNodes, key) => {
    const rootIndex = Number(key.split('|')[0])
    const ring = listNodes[0].ring
    const base = baseAngle(rootIndex)
    const r = ringRadius(ring)
    const arc = (rootCount === 1 ? Math.PI * 2 : sectorSpan) * r
    const cap = Math.max(1, Math.floor(arc / minChord))
    const origin = rootPos.get(rootIndex) || { x: cx, y: cy }
    const fill = listNodes.length / cap
    listNodes.forEach((n, i) => {
      const overflow = Math.floor(i / cap)
      const rr = r + overflow * ringGap * 0.45
      const idxInLayer = i % cap
      const countInLayer = Math.min(cap, listNodes.length - overflow * cap)
      let ang: number
      if (rootCount === 1) {
        ang = base + (idxInLayer / Math.max(countInLayer, 1)) * Math.PI * 2
      } else {
        const t = countInLayer === 1 ? 0.5 : idxInLayer / (countInLayer - 1)
        ang = base + (t - 0.5) * sectorSpan
      }
      const x = cx + rr * Math.cos(ang)
      const y = cy + rr * Math.sin(ang)
      const fs = Math.max(11, fontForRing(ring) - (fill > 1 ? (fill - 1) * 0.8 : 0))
      placed.push({ node: n, x, y, originX: origin.x, originY: origin.y, fontSize: fs, radius: rr, angle: ang })
    })
  })

  return placed
}

/** 关联度 → 虚线疏密(沿用旧映射):越强越密。 */
export function dashFor(strength: number): string {
  if (strength >= 3) return '8 3'
  if (strength === 2) return '5 6'
  return '2 9'
}
```

- [ ] **Step 2: 类型检查**

Run: `cd frontend && npx tsc -b`
Expected: 无错误(无输出 / 退出码 0)

- [ ] **Step 3: 提交**

```bash
git add frontend/src/lib/radar.ts
git commit -m "feat(radar): pure ring-graph merge/build/layout with per-ring readability"
```

---

### Task 9: `src/lib/api.ts` 改 subscribe 签名 + fetchRequirements

**Files:**
- Modify: `frontend/src/lib/api.ts:40-47`(`subscribe`),新增 `fetchRequirements`

- [ ] **Step 1: 改 `subscribe` 并加 `fetchRequirements`**

替换 `frontend/src/lib/api.ts:39-47`:
```ts
/** 创建/更新订阅:发送【完整句子列表】(换行拼接,form-urlencoded,CORS 简单请求)。后端返回 HTML 重定向,此处忽略 body。 */
export async function subscribe(email: string, sentences: string[], region = ''): Promise<void> {
  const body = new URLSearchParams({ email, sentences: sentences.join('\n'), region })
  await fetch(API_BASE + '/subscribe', {
    method: 'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    body: body.toString(),
  })
}

export interface RequirementsData {
  exists: boolean
  sentences: string[]
  status?: string
}

/** 拉取某邮箱订阅的句子列表(轻量,供定制页回填)。 */
export async function fetchRequirements(email: string): Promise<RequirementsData> {
  const r = await fetch(API_BASE + '/api/requirements?email=' + encodeURIComponent(email))
  if (!r.ok) throw new Error('requirements http ' + r.status)
  return r.json()
}
```

- [ ] **Step 2: 类型检查(会暴露旧调用方)**

Run: `cd frontend && npx tsc -b`
Expected: 报 `ManageAside.tsx` / `LoginPage.tsx` 调用 `subscribe(email, kw, r)`(string 当 string[])类型错 —— 这些在后续 Task 10/11/12 修复;本步仅确认 api.ts 自身无误,可临时 `git stash` 验证或接受这些跨文件错误待修。

- [ ] **Step 3: 提交**

```bash
git add frontend/src/lib/api.ts
git commit -m "feat(api): subscribe takes sentence list; add fetchRequirements"
```

---

## 前端阶段 —— 页面

### Task 10: `LoginPage` 只收邮箱 → 跳定制页

**Files:**
- Modify: `frontend/src/pages/LoginPage.tsx:13-29`(`submit`)

- [ ] **Step 1: 改 `submit`(去掉 subscribe / customRadar / dashboard)**

替换 `LoginPage.tsx:13-29` 的 `submit`:
```tsx
  const submit = async (e: FormEvent) => {
    e.preventDefault()
    const addr = email.trim()
    if (!addr || busy) return
    setBusy(true)
    window.localStorage.setItem('intelEmail', addr)
    // 登录后进定制页(分析界面登录前置);历史句子在定制页按 email 回填
    nav('/customize?email=' + encodeURIComponent(addr))
  }
```
`subscribe` 的 import(`LoginPage.tsx:4`)不再使用 → 删除该行 import。按钮文案"生成/进入"可保留。

- [ ] **Step 2: 类型检查**

Run: `cd frontend && npx tsc -b`
Expected: `LoginPage.tsx` 不再有 subscribe 相关错误(其余待修文件可能仍报)

- [ ] **Step 3: 提交**

```bash
git add frontend/src/pages/LoginPage.tsx
git commit -m "feat(login): capture email then go to customize (login-gated analysis)"
```

---

### Task 11: `Dashboard` 用单按钮替换 ManageAside

**Files:**
- Modify: `frontend/src/pages/Dashboard.tsx:9`(import)、`:103-106`(右栏)

- [ ] **Step 1: 删 ManageAside import,改右栏为单按钮**

`Dashboard.tsx:9` 删除 `import { ManageAside } ...`。

替换 `Dashboard.tsx:103-106`(`<div className="space-y-7">...`)的内容:
```tsx
              <div className="space-y-7">
                <div className="bg-surface border border-line rounded-[12px] p-4 sticky top-[74px]">
                  <h4 className="font-disp text-[13px] font-semibold mb-2">我的需求</h4>
                  <p className="text-[12px] text-muted mb-3 leading-relaxed">在分析页增删需求句、查看关键词网络,保存后自动重新发现信源并抓取。</p>
                  <a
                    href={'/customize?email=' + encodeURIComponent(data.email || email)}
                    className="block text-center font-semibold py-2.5 border border-line bg-surface text-ink rounded-[10px] cursor-pointer active:translate-y-px hover:border-brand"
                  >
                    管理我的需求 →
                  </a>
                </div>
                <SourcePanel sources={data.sources || []} />
              </div>
```

- [ ] **Step 2: 类型检查 + 构建**

Run: `cd frontend && npx tsc -b && npm run build`
Expected: 构建成功(Dashboard 不再引用 ManageAside)

- [ ] **Step 3: 提交**

```bash
git add frontend/src/pages/Dashboard.tsx
git commit -m "feat(dashboard): replace ManageAside form with single manage button"
```

---

### Task 12: `CustomizePage` 多句管理面 + 圈结构渲染 + 登录守卫 + 保存直连

**Files:**
- Modify: `frontend/src/pages/CustomizePage.tsx`(主组件重写;复用其展示型子组件)

**说明:** 复用不变 —— `OrbitBubble`/`FloatingBubbles`/`ShredField`/`buildShards`/`segment`/`cleanRoots`/`PRESET`/`POOL_*`/`STOPWORDS`/`DICT`/`polar`。删除旧 `assemble`/`buildGraph`/`buildGraphFromAI`/`mapFor`/`RoundMap`/`Graph`/`GraphNode`/`GraphEdge`/`NodeKind`/`Gen`/`dashFor`/`AIGroup`/`AIData`(改从 `radar.ts` 引入)。`NodeChip` 改为吃 `fontSize` 与 ring 着色。

- [ ] **Step 1: 顶部引入 radar 模块与新 API,加 `presetToAIData`**

`CustomizePage.tsx` 顶部 import 增加:
```tsx
import { fetchRequirements, subscribe } from '../lib/api'
import {
  mergeAnalyses, buildGraph, layoutGraph, dashFor,
  type AIData, type AIGroup, type Graph, type GraphNode, type PlacedNode,
} from '../lib/radar'
```
删除文件内自带的 `AIGroup`/`AIData` 接口、`assemble`/`buildGraph`/`buildGraphFromAI`/`mapFor`/`RoundMap`/图类型/`dashFor`/`polar` 之外的旧图逻辑(`CustomizePage.tsx:86-379` 中除 `segment`/`cleanRoots`/`STOPWORDS`/`DICT`/`PRESET`/`POOL_*`/`buildShards`/`Shard` 外的图相关定义)。`polar` 保留或改用 radar(此处保留本地 `polar` 不冲突亦可,统一用 radar.layoutGraph 后 `polar` 可删)。

新增本地"预设 → AIData(圈结构)"兜底转换(用现有 PRESET/POOL 的三桶映射成三圈):
```tsx
/** AI 不可用时:用本地预设把根词映射成圈结构 AIData(refine→圈1, relate→圈2, hidden→圈3 且标盲点)。 */
function presetToAIData(roots: string[]): AIData {
  const groups: AIGroup[] = roots.map((root, idx) => {
    const m = PRESET[root] || {
      refine: [root, POOL_REFINE[idx % POOL_REFINE.length]],
      relate: [POOL_RELATE[idx % POOL_RELATE.length], POOL_RELATE[(idx + 1) % POOL_RELATE.length]],
      hidden: [POOL_HIDDEN[idx % POOL_HIDDEN.length], POOL_HIDDEN[(idx + 1) % POOL_HIDDEN.length]],
    }
    const rings = [m.refine, m.relate, m.hidden].filter((r) => r && r.length)
    return { root, rings, blindspots: m.hidden || [] }
  })
  return { roots, groups }
}
```
(`PRESET` 的类型 `RoundMap` 若被删,改成内联 `Record<string,{refine:string[];relate:string[];hidden:string[]}>`。)

- [ ] **Step 2: 改 `fetchAnalyze` 解析 rings**

替换 `CustomizePage.tsx:354-365` 的 `fetchAnalyze`:
```tsx
async function fetchAnalyze(sentence: string): Promise<AIData> {
  const r = await fetch(API_BASE + '/api/analyze?q=' + encodeURIComponent(sentence))
  if (!r.ok) throw new Error('analyze http ' + r.status)
  const d = await r.json()
  const groups: AIGroup[] = (Array.isArray(d.groups) ? d.groups : [])
    .filter((g: Partial<AIGroup>): g is AIGroup => !!g && typeof g.root === 'string' && !!g.root)
    .map((g: AIGroup) => ({
      root: g.root,
      rings: Array.isArray(g.rings) ? g.rings.filter((x) => Array.isArray(x)) : [],
      blindspots: Array.isArray(g.blindspots) ? g.blindspots : [],
    }))
  if (!groups.length) throw new Error('analyze empty')
  const roots: string[] = Array.isArray(d.roots) && d.roots.length ? d.roots : groups.map((g) => g.root)
  return { roots, groups }
}
```

- [ ] **Step 3: 重写主组件状态机(多句累积 + 登录守卫 + hydrate + 增删 + 保存)**

把 `CustomizePage` 主组件(`CustomizePage.tsx:652` 起)的状态与逻辑改为以句子列表 + 每句缓存为核心。关键代码(替换原 phase/submitted/aiData/graph 相关 state 与 effect):
```tsx
export function CustomizePage() {
  const [sp] = useSearchParams()
  const nav = useNavigate()
  const reduced = useReducedMotion()

  // 登录守卫:分析页登录前置。缺 email → 去登录。
  const email = sp.get('email') || (typeof window !== 'undefined' ? window.localStorage.getItem('intelEmail') || '' : '')
  useEffect(() => { if (!email) nav('/login') }, [email, nav])

  const [kw, setKw] = useState('')
  const [phase, setPhase] = useState<'idle' | 'shred' | 'clean' | 'reveal' | 'web'>('idle')
  const [revealRing, setRevealRing] = useState(0)        // 逐圈发射:当前已揭示到的圈
  const [sentences, setSentences] = useState<string[]>([])
  const cacheRef = useRef<Map<string, AIData>>(new Map())  // 每句分析结果缓存
  const [cacheVer, setCacheVer] = useState(0)             // 缓存变更触发重算
  const [adding, setAdding] = useState<string | null>(null) // 正在跑动画的新句
  const prevIdsRef = useRef<Set<string>>(new Set())       // 上一版节点 id(只让新节点播发射)
  const [busy, setBusy] = useState(false)

  const [focus, setFocus] = useState<string | null>(null)
  const stageRef = useRef<HTMLDivElement | null>(null)
  const [stage, setStage] = useState({ w: 720, h: 540 })
  const timers = useRef<number[]>([])
  const clearTimers = useCallback(() => { timers.current.forEach((t) => window.clearTimeout(t)); timers.current = [] }, [])
  useEffect(() => () => clearTimers(), [clearTimers])

  // 进入即按 email 回填历史句子,逐句静默分析后展示融合大图
  useEffect(() => {
    if (!email) return
    let alive = true
    fetchRequirements(email)
      .then(async (r) => {
        if (!alive || !r.exists || !r.sentences.length) return
        await Promise.all(r.sentences.map(async (s) => {
          try { cacheRef.current.set(s, await fetchAnalyze(s)) }
          catch { cacheRef.current.set(s, presetToAIData(cleanRoots(segment(s)))) }
        }))
        if (!alive) return
        setSentences(r.sentences)
        setCacheVer((v) => v + 1)
        setRevealRing(99)        // 历史句直接全显
        setPhase('web')
      })
      .catch(() => {})
    return () => { alive = false }
  }, [email])

  // 融合图(从缓存重算;删句/加句都走这里)
  const graph = useMemo<Graph | null>(() => {
    void cacheVer
    const datas = sentences.map((s) => cacheRef.current.get(s)).filter(Boolean) as AIData[]
    if (!datas.length) return null
    return buildGraph(mergeAnalyses(datas))
  }, [sentences, cacheVer])

  // 加一句:碎纸→清洗→(AI 分析)→逐圈发射→并入大图
  const addSentence = useCallback((raw: string) => {
    const v = raw.trim()
    if (!v || sentences.includes(v)) return
    prevIdsRef.current = new Set((graph?.nodes || []).map((n) => n.id))
    clearTimers()
    setAdding(v); setKw(''); setRevealRing(0)
    const land = (data: AIData) => {
      cacheRef.current.set(v, data)
      setSentences((prev) => prev.includes(v) ? prev : [...prev, v])
      setCacheVer((x) => x + 1)
      setAdding(null)
      // 逐圈发射:按合并后最大圈数推进 revealRing
      const merged = buildGraph(mergeAnalyses([...sentences.map((s) => cacheRef.current.get(s)!), data].filter(Boolean) as AIData[]))
      const K = Math.max(1, merged.maxRing)
      if (reduced) { setRevealRing(99); setPhase('web'); return }
      setPhase('reveal')
      for (let k = 1; k <= K; k += 1) timers.current.push(window.setTimeout(() => setRevealRing(k), 250 + (k - 1) * 700))
      timers.current.push(window.setTimeout(() => { setRevealRing(99); setPhase('web') }, 250 + K * 700))
    }
    fetchAnalyze(v).then(land).catch(() => land(presetToAIData(cleanRoots(segment(v)))))
    if (reduced) { setPhase('clean'); return }
    setPhase('shred')
    timers.current.push(window.setTimeout(() => setPhase('clean'), 1300))
  }, [sentences, graph, reduced, clearTimers])

  const deleteSentence = useCallback((s: string) => {
    cacheRef.current.delete(s)
    setSentences((prev) => prev.filter((x) => x !== s))
    setCacheVer((x) => x + 1)
    prevIdsRef.current = new Set()  // 删后全显,不重播
    setRevealRing(99)
  }, [])

  const save = useCallback(async () => {
    if (!email || !sentences.length || busy) return
    setBusy(true)
    try { await subscribe(email, sentences) } catch { /* 失败也进 dashboard 显示空态/重试 */ }
    nav('/dashboard?email=' + encodeURIComponent(email))
  }, [email, sentences, busy, nav])

  // 碎纸/清洗用当前正在加的句子;清洗结束由 addSentence 的定时器接管 reveal
  const tokens = useMemo(() => (adding ? segment(adding) : []), [adding])
  const shards = useMemo(() => (tokens.length ? buildShards(tokens) : []), [tokens])

  // ResizeObserver 测量舞台(同旧)
  useEffect(() => {
    const el = stageRef.current
    if (!el) return
    const ro = new ResizeObserver((entries) => { const r = entries[0]?.contentRect; if (r) setStage({ w: r.width, h: r.height }) })
    ro.observe(el)
    return () => ro.disconnect()
  }, [phase])

  const placed = useMemo<PlacedNode[]>(() => (graph ? layoutGraph(graph, stage) : []), [graph, stage])
  const posById = useMemo(() => { const m = new Map<string, { x: number; y: number }>(); placed.forEach((p) => m.set(p.node.id, { x: p.x, y: p.y })); return m }, [placed])

  // hover 邻接高亮(同旧思路,改用新 graph)
  const neighborIds = useMemo(() => {
    if (!focus || !graph) return null
    const set = new Set<string>([focus])
    graph.edges.forEach((e) => { if (e.from === focus) set.add(e.to); if (e.to === focus) set.add(e.from) })
    return set
  }, [focus, graph])
  // ... 渲染见 Step 4/5
```

- [ ] **Step 4: `NodeChip` 改吃 `fontSize` + ring 着色**

把 `NodeChip`(`CustomizePage.tsx:539-648`)的入参 `node: GraphNode` 换成新类型,加 `fontSize: number`;着色按 `node.kind`(`'root'` 绿、`'blind'` amber、`'word'` 白),并把 `style` 里的 `fontSize` 用传入值。关键改动:
```tsx
function NodeChip({ node, x, y, originX, originY, fontSize, dimmed, active, delay, reduced, instant, onEnter, onLeave }: {
  node: GraphNode; x: number; y: number; originX: number; originY: number; fontSize: number
  dimmed: boolean; active: boolean; delay: number; reduced: boolean | null; instant: boolean
  onEnter: () => void; onLeave: () => void
}) {
  const isRoot = node.kind === 'root'
  const isBlind = node.kind === 'blind'
  const palette: CSSProperties = isRoot
    ? { color: '#06120F', background: 'var(--color-brandd)', border: '1px solid var(--color-brandd)', fontWeight: 600 }
    : isBlind
      ? { color: 'var(--color-amber)', background: 'rgba(180,121,31,.10)', border: '1px solid rgba(180,121,31,.45)', fontWeight: 500 }
      : { color: 'rgba(255,255,255,.92)', background: 'rgba(255,255,255,.06)', border: '1px solid rgba(255,255,255,.16)', fontWeight: 500 }
  const launchX = isRoot ? 0 : originX - x
  const launchY = isRoot ? 0 : originY - y
  // instant=true(历史句/已存在节点)→ 不播发射,直接就位
  return (
    <motion.button
      type="button"
      onMouseEnter={onEnter} onMouseLeave={onLeave} onFocus={onEnter} onBlur={onLeave}
      className="absolute z-10 inline-flex min-h-[44px] -translate-x-1/2 -translate-y-1/2 cursor-pointer items-center gap-1.5 rounded-full px-3.5 leading-none whitespace-nowrap"
      style={{ left: x, top: y, fontSize, fontFamily: isBlind ? 'var(--font-mono)' : 'var(--font-sans)', ...palette }}
      initial={reduced || instant ? { opacity: 1, scale: 1, x: 0, y: 0 } : { opacity: 0, scale: 0.4, x: launchX, y: launchY }}
      animate={{ opacity: dimmed ? 0.16 : 1, scale: active ? 1.08 : 1, x: 0, y: 0,
        boxShadow: active ? (isRoot ? '0 0 0 4px rgba(79,179,158,.20)' : isBlind ? '0 0 0 4px rgba(180,121,31,.18)' : '0 0 0 4px rgba(255,255,255,.10)') : '0 0 0 0 transparent' }}
      transition={reduced || instant ? { duration: 0 } : { duration: 0.6, ease: [0.16, 1, 0.3, 1], delay, opacity: { duration: 0.4, delay } }}
    >
      {isBlind && <span className="inline-block h-1.5 w-1.5 shrink-0 rounded-full" style={{ background: 'var(--color-amber)' }} aria-hidden />}
      {node.label}
    </motion.button>
  )
}
```

- [ ] **Step 5: 渲染:句子列表面板 + 输入 + 圈结构图(节点/边按 ring 与 revealRing 门控)**

主组件 return 结构要点(在原三块 AnimatePresence 基础上调整):
1. 顶部步骤条:`stepLabel` 改为 `idle/shred/clean/reveal/web` 文案。
2. **句子列表面板**(图区上方,`web`/`reveal` 时显示):
```tsx
{(phase === 'web' || phase === 'reveal') && (
  <div className="w-full max-w-[760px] mx-auto mb-3">
    <div className="mb-2 font-mono text-[11px] tracking-[0.2em]" style={{ color: 'rgba(255,255,255,.42)' }}>
      我的需求 · {sentences.length} 条
    </div>
    <div className="flex flex-col gap-1.5">
      {sentences.map((s) => (
        <div key={s} className="flex items-center justify-between gap-2 rounded-[10px] px-3 py-2"
          style={{ background: 'rgba(255,255,255,.04)', border: '1px solid rgba(255,255,255,.1)' }}>
          <span className="text-[13px]" style={{ color: 'rgba(255,255,255,.85)' }}>{s}</span>
          <button type="button" onClick={() => deleteSentence(s)} aria-label="删除这条需求"
            className="shrink-0 text-[12px] cursor-pointer" style={{ color: 'rgba(255,255,255,.4)' }}>🗑</button>
        </div>
      ))}
    </div>
    <form onSubmit={(e) => { e.preventDefault(); addSentence(kw) }} className="mt-2 flex items-center gap-2">
      <input value={kw} onChange={(e) => setKw(e.target.value)} placeholder="再加一句需求…"
        className="min-w-0 flex-1 rounded-full px-4 py-2.5 text-[14px] outline-none"
        style={{ background: 'rgba(255,255,255,.06)', border: '1px solid rgba(255,255,255,.16)', color: '#fff' }} />
      <button type="submit" disabled={!kw.trim()} className="shrink-0 rounded-full px-4 py-2.5 text-[13px] font-medium disabled:opacity-40"
        style={{ background: 'var(--color-brand)', color: '#fff' }}>➕ 添加</button>
    </form>
  </div>
)}
```
3. **节点门控**(替换原 `placed.map` 里的 gen 门控):
```tsx
{placed.map((p) => {
  const isNew = !prevIdsRef.current.has(p.node.id)
  // 逐圈发射:新节点在其 ring 被揭示前先不渲染;老节点恒显
  if (isNew && p.node.ring > revealRing) return null
  const dimmed = !!neighborIds && !neighborIds.has(p.node.id)
  const active = focus === p.node.id
  const origin = { x: p.originX, y: p.originY }
  const delay = p.node.kind === 'root' ? 0.05 + p.node.rootIndex * 0.06 : 0.2
  return (
    <NodeChip key={p.node.id} node={p.node} x={p.x} y={p.y} originX={origin.x} originY={origin.y}
      fontSize={p.fontSize} dimmed={dimmed} active={active} delay={delay} reduced={reduced}
      instant={!isNew} onEnter={() => setFocus(p.node.id)} onLeave={() => setFocus(null)} />
  )
})}
```
4. **边门控**(替换原 edges.map 的 gen 判断):新边在其 ring 揭示前不画;`strokeDasharray={dashFor(e.strength)}`;端点取 `posById`。把 `if (e.gen > maxGen) return null` 改为:
```tsx
const toNew = !prevIdsRef.current.has(e.to)
if (toNew && e.ring > revealRing) return null
```
5. **idle 块**保留原 `FloatingBubbles` + 输入(仅当 `sentences.length===0 && phase==='idle'`),其确认改为 `addSentence(kw)`。
6. **保存按钮**:`web` 时显示,`onClick={save}`,`disabled={busy || !sentences.length}`,文案"保存我的雷达 →";另一个"重新输入"改为清空(`setSentences([]); cacheRef.current.clear(); setCacheVer(v=>v+1); setPhase('idle')`)。
7. 删除原 `/api/discover` 信源面板沿用(可保留,触发改为 `addSentence` 内对新句触发;若简化先移除,信源在 Dashboard 已展示)。**本计划:保留原 discover 展示,触发点改到 `addSentence` 的 `land()` 成功后对该句调用。**

- [ ] **Step 6: 类型检查 + 构建**

Run: `cd frontend && npx tsc -b && npm run build`
Expected: 构建成功,无类型错误。

- [ ] **Step 7: 提交**

```bash
git add frontend/src/pages/CustomizePage.tsx
git commit -m "feat(customize): multi-sentence accumulation, ring graph, login guard, direct subscribe"
```

---

### Task 13: 端到端冒烟(后端本地 + 前端构建)

**Files:** 无改动(验证)

- [ ] **Step 1: 起本地后端**

Run: `python3 web.py 8080`(后台)
Expected: 打印 `web 启动于 :8080`

- [ ] **Step 2: 验 analyze 返回 rings**

Run: `curl -sS -G 'http://127.0.0.1:8080/api/analyze' --data-urlencode 'q=我想做墨西哥的鞋子市场' | python3 -m json.tool`
Expected: JSON 含 `groups[].rings`(二维数组)与 `blindspots`,无 `refine/relate/hidden`。

- [ ] **Step 3: 验订阅(多句)→ requirements 回填**

Run:
```bash
curl -sS -X POST 'http://127.0.0.1:8080/subscribe' \
  --data-urlencode 'email=smoke@x.com' \
  --data-urlencode $'sentences=我想做墨西哥的鞋子市场\n还想看美国的关税政策' \
  --data-urlencode 'region=' -i | head -3
curl -sS -G 'http://127.0.0.1:8080/api/requirements' --data-urlencode 'email=smoke@x.com' | python3 -m json.tool
```
Expected: 第一条返回 200 + 重定向 meta;第二条 `{"exists": true, "sentences": ["我想做墨西哥的鞋子市场","还想看美国的关税政策"], "status": "..."}`。

- [ ] **Step 4: 验 dashboard topic**

Run: `curl -sS -G 'http://127.0.0.1:8080/api/dashboard' --data-urlencode 'email=smoke@x.com' | python3 -c "import sys,json;print(json.load(sys.stdin)['topic'])"`
Expected: `我想做墨西哥的鞋子市场 等2条需求`

- [ ] **Step 5: 前端整包构建**

Run: `cd frontend && npm run build`
Expected: `dist/` 产出成功,无类型/构建错误。

- [ ] **Step 6: 关后端 + 全量后端测试**

Run: `python3 -m pytest multi_sentence_test.py -v`(并停掉后台 `web.py`)
Expected: 全 PASS。

- [ ] **Step 7: 提交(冒烟无代码改动则跳过;如有微调一并提交)**

```bash
git add -A && git commit -m "test: end-to-end smoke for multi-sentence flow" || true
```

---

## 自检(Self-Review)

**1. Spec 覆盖:**
- 数据模型 `subs.sentences` → Task 1/3 ✓
- `save_sub`/`/subscribe`/`/api/requirements`/`populate_sub`/`api_dashboard topic`/`analyze_demand 圈结构` → Task 3/4/5/6/7/2 ✓
- 前端 radar 核心(merge/build/layout 逐圈可读性)→ Task 8 ✓
- `api.ts` subscribe 签名 + fetchRequirements → Task 9 ✓
- LoginPage 只收邮箱 → Task 10 ✓;Dashboard 单按钮 + SourcePanel 保留 → Task 11 ✓
- CustomizePage 多句增删/登录守卫/hydrate/圈渲染/动画泛化/保存直连 → Task 12 ✓
- 无上限(句子/根/圈)→ analyze cap 8 仅单句防滥用,前端 merge 无限额 ✓;localStorage.customRadar 删除 → Task 10/12 不再写 ✓
- 端到端 → Task 13 ✓

**2. 占位扫描:** 无 TBD/TODO;每个 code step 都给了实际代码与命令。

**3. 类型一致性:**
- `AIData`/`AIGroup`(rings:string[][], blindspots:string[])在 radar.ts(Task 8)定义,backends 输出(Task 2)、fetchAnalyze(Task 12 Step2)、mergeAnalyses 入参一致。
- `subscribe(email, sentences: string[], region?)` 在 api.ts(Task 9)定义,LoginPage 不再调用(Task 10)、CustomizePage.save 调用(Task 12)、ManageAside 被删(Task 11)一致。
- `GraphNode.kind` 取值 `'root'|'word'|'blind'`,buildGraph(Task 8)产出与 NodeChip(Task 12 Step4)着色判断一致(`isRoot`/`isBlind`)。
- `PlacedNode.fontSize` 由 layoutGraph 产出(Task 8),NodeChip 入参消费(Task 12)一致。
- 后端 `_clean_sentences`/`_parse_sentences`/`_topic_from_sentences`/`api_requirements`/`_merge_discoveries` 在各自 Task 定义且被对应调用方引用,命名一致。

**已知后续风险(非阻塞):** Task 9 完成后到 Task 10/12 完成前,跨文件类型错误会短暂存在(subscribe 签名变更);按顺序执行到 Task 12 后清零。Task 13 Step3 的 curl `$'...\n...'` 需 bash(zsh 亦支持 `$'...'`),Expected 已据此写。
