# 投递层接通 + Dashboard 数据变真 实现计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 把"投递"端到端接通(复用 `Channel` 抽象 + 激活休眠的 `deliveries` 表,本轮落 outbox 不真发),并把 Dashboard 上写死的 NEW/天数/心跳换成基于 `sub_items.ts` 与 `sub_seen` 的真值。

**Architecture:** 新增薄编排器 `delivery.py`(候选取生产已匹配的 `sub_items`、查 `deliveries` 去重、经通道 push),接进 `ingest_daemon` 实时线;新增侧表 `sub_seen` 记"上次查看",`web.py api_dashboard` 据此真算 NEW/天数,心跳用 `max(sub_items.ts)`。不重跑 engine 匹配、不碰支付。

**Tech Stack:** Python 标准库(`http.server` 风格、`sqlite3`)、pytest(`*_test.py` + `tmp_path` + `monkeypatch`);前端 React 19 + Vite。

**Spec:** `docs/superpowers/specs/2026-06-21-delivery-layer-and-live-dashboard-design.md`

---

## 文件结构

| 文件 | 动作 | 职责 |
|---|---|---|
| `web.py` | Modify | 加 `sub_seen` 建表 + `get_seen`/`set_seen`/`_new_and_age`/`_fmt_ago` 助手;`api_dashboard` 接线真值 |
| `web_test.py` | Modify | 新助手单测 |
| `delivery.py` | Create | 投递编排器 `route_pending` |
| `delivery_test.py` | Create | 投递单测 |
| `ingest_daemon.py` | Modify | 接入投递(`_channels`/`_deliver`/`_tick`),`main` 改用 `_tick` |
| `ingest_daemon_test.py` | Modify | `_tick`/`_deliver` 单测 |
| `frontend/src/components/*.tsx`, `frontend/src/pages/DashboardPage.tsx` | Modify | Dashboard 路径组件去 demo 兜底 → 空态 |

依赖顺序:Task 1 → 2 → 3(web 真值);Task 4 → 5(投递);Task 6(前端)。Task 1-3 与 4-5 相互独立。

---

## Task 1: `sub_seen` 表 + get_seen/set_seen 助手

**Files:**
- Modify: `web.py:26-44`(`_ensure_schema`)、新增助手于 `set_tier` 之后(`web.py:132` 附近)
- Test: `web_test.py`

- [ ] **Step 1: 写失败测试**

在 `web_test.py` 末尾追加:

```python
def test_seen_roundtrip(tmp_path, monkeypatch):
    db = str(tmp_path / "subs.db")
    c = sqlite3.connect(db)
    c.execute("CREATE TABLE sub_seen(sub_id TEXT PRIMARY KEY, ts REAL)")
    c.commit(); c.close()
    monkeypatch.setattr(web, "SUBS_DB", db)
    assert web.get_seen("s1") is None          # 无行 → None
    web.set_seen("s1", 1000.0)
    assert web.get_seen("s1") == 1000.0
    web.set_seen("s1", 2000.0)                  # 幂等覆盖
    assert web.get_seen("s1") == 2000.0
```

- [ ] **Step 2: 跑测试确认失败**

Run: `cd /Users/prayer/cy/ops/intel-engine && python3 -m pytest web_test.py::test_seen_roundtrip -v`
Expected: FAIL（`AttributeError: module 'web' has no attribute 'get_seen'`）

- [ ] **Step 3: 实现助手 + 建表**

在 `web.py` 的 `_ensure_schema` 里,`sub_analysis` 建表(`web.py:41`)之后加一行:

```python
        c.execute("CREATE TABLE IF NOT EXISTS sub_seen(sub_id TEXT PRIMARY KEY, ts REAL)")
```

在 `set_tier`(`web.py:127-132`)之后新增:

```python
def get_seen(sub_id):
    """该订阅上次被真正打开 Dashboard 的时刻;无记录 → None。"""
    try:
        c = sdb(); r = c.execute("SELECT ts FROM sub_seen WHERE sub_id=?", (sub_id,)).fetchone(); c.close()
        return r["ts"] if r and r["ts"] is not None else None
    except Exception:
        return None

def set_seen(sub_id, ts):
    """记录'看过'时刻(进 Dashboard 时调用)。幂等覆盖。"""
    try:
        c = sdb(); c.execute("INSERT OR REPLACE INTO sub_seen(sub_id, ts) VALUES(?,?)", (sub_id, ts)); c.commit(); c.close()
    except Exception:
        pass
```

- [ ] **Step 4: 跑测试确认通过**

Run: `cd /Users/prayer/cy/ops/intel-engine && python3 -m pytest web_test.py::test_seen_roundtrip -v`
Expected: PASS

- [ ] **Step 5: 提交**

```bash
git add web.py web_test.py
git commit -m "feat(web): sub_seen 表 + get_seen/set_seen 助手"
```

---

## Task 2: NEW/天数 + 心跳格式化 纯助手

**Files:**
- Modify: `web.py`(新增 `_new_and_age`、`_fmt_ago`、`HEARTBEAT_NEXT`,置于 `get_seen`/`set_seen` 之后)
- Test: `web_test.py`

- [ ] **Step 1: 写失败测试**

在 `web_test.py` 末尾追加:

```python
def test_new_and_age():
    item_ts = {"a": 1000.0, "b": 2000.0, "c": None}
    now = 1000.0 + 3 * 86400          # a 距今 3 天
    out, cnt = web._new_and_age(item_ts, prev=1500.0, now=now)
    assert out["b"]["isNew"] is True   # ts 2000 > prev 1500
    assert out["a"]["isNew"] is False  # ts 1000 <= prev 1500
    assert out["a"]["ageDays"] == 3
    assert out["c"]["isNew"] is False and out["c"]["ageDays"] == 0  # ts 空容错
    assert cnt == 1

def test_new_and_age_first_visit_no_new():
    item_ts = {"a": 1000.0, "b": 2000.0}
    out, cnt = web._new_and_age(item_ts, prev=None, now=3000.0)   # 首访 prev=None
    assert cnt == 0 and all(not v["isNew"] for v in out.values())

def test_fmt_ago():
    now = 1_000_000.0
    assert web._fmt_ago(None, now) == "监测中"
    assert web._fmt_ago(now - 30, now) == "刚刚"
    assert web._fmt_ago(now - 120, now) == "2 分钟前"
    assert web._fmt_ago(now - 7200, now) == "2 小时前"
    assert web._fmt_ago(now - 2 * 86400, now) == "2 天前"
```

- [ ] **Step 2: 跑测试确认失败**

Run: `cd /Users/prayer/cy/ops/intel-engine && python3 -m pytest web_test.py::test_new_and_age web_test.py::test_fmt_ago -v`
Expected: FAIL（`module 'web' has no attribute '_new_and_age'`）

- [ ] **Step 3: 实现助手**

在 `web.py` 的 `set_seen` 之后新增:

```python
HEARTBEAT_NEXT = "约 20 分钟后"   # 对齐 ingest_daemon RSS 增量节奏(RSS_INTERVAL=1200s)

def _new_and_age(item_ts, prev, now):
    """item_ts: {item_id: ts(可空)}; prev: 上次查看 ts 或 None。
    返回 ({item_id: {"isNew":bool, "ageDays":int}}, newCount)。首访(prev=None)一律不标 NEW。"""
    out = {}; cnt = 0
    for iid, ts in item_ts.items():
        is_new = (prev is not None) and (ts is not None) and (ts > prev)
        age = int((now - ts) // 86400) if ts else 0
        out[iid] = {"isNew": is_new, "ageDays": age}
        if is_new:
            cnt += 1
    return out, cnt

def _fmt_ago(ts, now):
    """时间戳 → '刚刚/N 分钟前/N 小时前/N 天前';空 → '监测中'。"""
    if not ts:
        return "监测中"
    d = max(0, now - ts)
    if d < 60:
        return "刚刚"
    if d < 3600:
        return f"{int(d // 60)} 分钟前"
    if d < 86400:
        return f"{int(d // 3600)} 小时前"
    return f"{int(d // 86400)} 天前"
```

- [ ] **Step 4: 跑测试确认通过**

Run: `cd /Users/prayer/cy/ops/intel-engine && python3 -m pytest web_test.py -k "new_and_age or fmt_ago" -v`
Expected: PASS（3 passed）

- [ ] **Step 5: 提交**

```bash
git add web.py web_test.py
git commit -m "feat(web): NEW/天数/心跳格式化纯助手"
```

---

## Task 3: api_dashboard 接线真值(替掉写死的 isNew/ageDays/心跳)

**Files:**
- Modify: `web.py:644-645`(取 ts)、`web.py:649`(now/prev/映射)、`web.py:661`(条目字段)、`web.py:665` 后(写 seen)、`web.py:683`(心跳)

- [ ] **Step 1: 取 sub_items 的 ts**

把 `web.py:644-645`:

```python
    sc = sdb(); item_ids = [r["item_id"] for r in sc.execute(
        "SELECT item_id FROM sub_items WHERE sub_id=? ORDER BY rowid DESC", (sub_id,)).fetchall()]; sc.close()
```

改为:

```python
    sc = sdb(); _si = sc.execute(
        "SELECT item_id, ts FROM sub_items WHERE sub_id=? ORDER BY rowid DESC", (sub_id,)).fetchall(); sc.close()
    item_ids = [r["item_id"] for r in _si]
    item_ts = {r["item_id"]: r["ts"] for r in _si}
    now = time.time()
    prev_seen = get_seen(sub_id)
    new_age, _ = _new_and_age(item_ts, prev_seen, now)
```

- [ ] **Step 2: 条目字段用真值**

把 `web.py:661`:

```python
            "ageLabel": r["recency"] or "", "ageDays": i, "isNew": i < 3,
```

改为:

```python
            "ageLabel": r["recency"] or "", "ageDays": new_age.get(iid, {}).get("ageDays", 0), "isNew": new_age.get(iid, {}).get("isNew", False),
```

- [ ] **Step 3: 心跳真值 + 写回 seen**

把 `web.py:683`:

```python
    heartbeat = {"lastCrawl": "今日", "next": "明日 09:00", "official": n_off, "authoritative": n_auth, "newCount": week_new}
```

改为:

```python
    last_crawl_ts = max([t for t in item_ts.values() if t], default=None)
    heartbeat = {"lastCrawl": _fmt_ago(last_crawl_ts, now), "next": HEARTBEAT_NEXT,
                 "official": n_off, "authoritative": n_auth, "newCount": week_new}
    set_seen(sub_id, now)
```

（`week_new` 在 `web.py:675` 已是 `sum(... it["isNew"])`,本任务后即真值,无需改。）

- [ ] **Step 4: 冒烟验证(import + 全量回归)**

Run: `cd /Users/prayer/cy/ops/intel-engine && python3 -c "import web" && python3 -m pytest web_test.py -v`
Expected: import 无错;web_test 全 PASS（含 Task 1/2 用例）。

- [ ] **Step 5: 提交**

```bash
git add web.py
git commit -m "feat(web): api_dashboard 的 NEW/天数/心跳接真实时间戳"
```

---

## Task 4: `delivery.py` 投递编排器

**Files:**
- Create: `delivery.py`
- Test: `delivery_test.py`

- [ ] **Step 1: 写失败测试**

新建 `delivery_test.py`:

```python
import delivery, sqlite3
from channels import FileChannel

def _seed(subs_db, radar_db):
    sc = sqlite3.connect(subs_db)
    sc.execute("CREATE TABLE subs(sub_id TEXT, channel TEXT, user_addr TEXT)")
    sc.execute("CREATE TABLE sub_items(sub_id TEXT, item_id TEXT, ts REAL, PRIMARY KEY(sub_id,item_id))")
    sc.execute("INSERT INTO subs VALUES('s1','email','u@x')")
    sc.execute("INSERT INTO sub_items VALUES('s1','i1',100.0)")
    sc.execute("INSERT INTO sub_items VALUES('s1','i2',200.0)")
    sc.commit(); sc.close()
    rc = sqlite3.connect(radar_db)
    rc.execute("CREATE TABLE items(item_id TEXT PRIMARY KEY, title TEXT, summary TEXT, so_what TEXT, region TEXT, source_url TEXT)")
    rc.execute("INSERT INTO items(item_id,title,summary,so_what,region,source_url) VALUES('i1','T1','S1','SW1','墨西哥','http://x/1')")
    rc.execute("INSERT INTO items(item_id,title,summary,so_what,region,source_url) VALUES('i2','T2','S2','SW2','墨西哥','http://x/2')")
    rc.commit(); rc.close()

def test_route_pending_delivers_then_idempotent(tmp_path):
    subs_db = str(tmp_path / "subs.db"); radar_db = str(tmp_path / "radar.db"); _seed(subs_db, radar_db)
    ch = {"email": FileChannel(inbox="_none", outbox_dir=str(tmp_path / "outbox"))}
    rep = delivery.route_pending(ch, subs_path=subs_db, radar_path=radar_db)
    assert rep == [("s1", 2)]
    c = sqlite3.connect(subs_db); n = c.execute("SELECT COUNT(*) FROM deliveries").fetchone()[0]; c.close()
    assert n == 2                                  # deliveries 写入
    rep2 = delivery.route_pending(ch, subs_path=subs_db, radar_path=radar_db)
    assert rep2 == []                              # 幂等:已投递不再投

def test_route_pending_push_fail_no_mark(tmp_path):
    subs_db = str(tmp_path / "subs.db"); radar_db = str(tmp_path / "radar.db"); _seed(subs_db, radar_db)
    class DeadChannel:
        def push(self, addr, alerts): return False
    rep = delivery.route_pending({"email": DeadChannel()}, subs_path=subs_db, radar_path=radar_db)
    assert rep == []
    c = sqlite3.connect(subs_db); n = c.execute("SELECT COUNT(*) FROM deliveries").fetchone()[0]; c.close()
    assert n == 0                                  # push 失败 → 不写 deliveries(下轮重试)
```

- [ ] **Step 2: 跑测试确认失败**

Run: `cd /Users/prayer/cy/ops/intel-engine && python3 -m pytest delivery_test.py -v`
Expected: FAIL（`ModuleNotFoundError: No module named 'delivery'`）

- [ ] **Step 3: 实现 `delivery.py`**

新建 `delivery.py`:

```python
#!/usr/bin/env python3
"""投递编排器: 把已匹配进 sub_items、未投递的条目经用户通道推出去。
候选取生产已匹配好的 sub_items(不重跑匹配), 查 deliveries 去重, push 成功才写 deliveries。
本轮通道由调用方注入(ingest_daemon 注册 FileChannel→outbox); 真发只需把通道换成 EmailChannel。"""
import os, sqlite3, time
from engine import OutboundAlert

BASE = os.path.dirname(os.path.abspath(__file__))
SUBS = os.path.join(BASE, "subs.db")
RADAR = os.path.join(BASE, "radar.db")

def route_pending(channels, topk=8, subs_path=None, radar_path=None):
    """channels: {channel_name: Channel}。返回 [(sub_id, 投递条数)]。"""
    sp = subs_path or SUBS; rp = radar_path or RADAR
    sc = sqlite3.connect(sp, timeout=30); sc.row_factory = sqlite3.Row
    sc.execute("CREATE TABLE IF NOT EXISTS deliveries(sub_id TEXT, item_id TEXT, ts REAL, PRIMARY KEY(sub_id,item_id))")
    rc = sqlite3.connect(rp, timeout=30); rc.row_factory = sqlite3.Row
    report = []
    try:
        subs = sc.execute("SELECT sub_id, channel, user_addr FROM subs WHERE channel='email'").fetchall()
        for s in subs:
            pend = sc.execute(
                "SELECT si.item_id FROM sub_items si "
                "LEFT JOIN deliveries d ON d.sub_id=si.sub_id AND d.item_id=si.item_id "
                "WHERE si.sub_id=? AND d.item_id IS NULL ORDER BY si.ts DESC LIMIT ?",
                (s["sub_id"], topk)).fetchall()
            if not pend:
                continue
            alerts, ids = [], []
            for p in pend:
                it = rc.execute("SELECT title, summary, so_what, source_url, region FROM items WHERE item_id=?",
                                (p["item_id"],)).fetchone()
                if not it:
                    continue
                alerts.append(OutboundAlert(it["title"] or "", it["summary"] or "", it["so_what"] or "",
                                            it["source_url"] or "", it["region"] or "", 0.0))
                ids.append(p["item_id"])
            if not alerts:
                continue
            ch = channels.get(s["channel"])
            if ch and ch.push(s["user_addr"], alerts):
                now = time.time()
                for iid in ids:
                    sc.execute("INSERT OR IGNORE INTO deliveries VALUES(?,?,?)", (s["sub_id"], iid, now))
                sc.commit()
                report.append((s["sub_id"], len(ids)))
        return report
    finally:
        sc.close(); rc.close()
```

- [ ] **Step 4: 跑测试确认通过**

Run: `cd /Users/prayer/cy/ops/intel-engine && python3 -m pytest delivery_test.py -v`
Expected: PASS（2 passed）

- [ ] **Step 5: 提交**

```bash
git add delivery.py delivery_test.py
git commit -m "feat(delivery): route_pending 投递编排(sub_items→去重→通道push)"
```

---

## Task 5: `ingest_daemon` 接入投递

**Files:**
- Modify: `ingest_daemon.py:105-119`(`main` 重构 + 新增 `_channels`/`_deliver`/`_tick`)
- Test: `ingest_daemon_test.py`

- [ ] **Step 1: 写失败测试**

在 `ingest_daemon_test.py` 末尾追加:

```python
def test_deliver_routes(monkeypatch):
    import ingest_daemon, delivery
    seen = {}
    monkeypatch.setattr(delivery, "route_pending", lambda ch, **k: (seen.__setitem__("ch", ch), [("s1", 2)])[1])
    ingest_daemon.CHANNELS = None                  # 重置惰性单例
    rep = ingest_daemon._deliver()
    assert rep == [("s1", 2)]
    assert "email" in seen["ch"]                   # 注册了 email 通道

def test_tick_delivers_after_each_due_layer(monkeypatch):
    import ingest_daemon
    calls = []
    monkeypatch.setattr(ingest_daemon, "layer_rss", lambda: calls.append("rss"))
    monkeypatch.setattr(ingest_daemon, "layer_official", lambda: calls.append("official"))
    monkeypatch.setattr(ingest_daemon, "_deliver", lambda: calls.append("deliver"))
    last = ingest_daemon._tick({"rss": 0.0, "official": 0.0}, 9999.0)   # 两层都 due
    assert calls == ["rss", "deliver", "official", "deliver"]
    assert last["rss"] == 9999.0 and last["official"] == 9999.0

def test_tick_skips_not_due(monkeypatch):
    import ingest_daemon
    calls = []
    monkeypatch.setattr(ingest_daemon, "layer_rss", lambda: calls.append("rss"))
    monkeypatch.setattr(ingest_daemon, "layer_official", lambda: calls.append("official"))
    monkeypatch.setattr(ingest_daemon, "_deliver", lambda: calls.append("deliver"))
    last = ingest_daemon._tick({"rss": 9000.0, "official": 9000.0}, 9100.0)   # 都未到间隔
    assert calls == []
    assert last["rss"] == 9000.0
```

- [ ] **Step 2: 跑测试确认失败**

Run: `cd /Users/prayer/cy/ops/intel-engine && python3 -m pytest ingest_daemon_test.py -k "deliver or tick" -v`
Expected: FAIL（`module 'ingest_daemon' has no attribute '_deliver'`）

- [ ] **Step 3: 重构 `main` + 新增投递钩子**

把 `ingest_daemon.py:105-119` 的整个 `main(...)` 函数替换为:

```python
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
    """单次调度(时间外部注入便于测试)。due 的层跑完即触发投递。"""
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
```

- [ ] **Step 4: 跑测试确认通过**

Run: `cd /Users/prayer/cy/ops/intel-engine && python3 -m pytest ingest_daemon_test.py -v`
Expected: PASS（含原有 layer/due 用例 + 新 deliver/tick 用例）

- [ ] **Step 5: 提交**

```bash
git add ingest_daemon.py ingest_daemon_test.py
git commit -m "feat(ingest_daemon): 实时线每层跑完触发投递(_tick/_deliver)"
```

---

## Task 6: 前端 — Dashboard 路径 demo 兜底收口

> 说明:这些 `.tsx` 内部结构需现场读取后按统一模式改,**不要凭记忆编 JSX**。先 Read 再改。

**Files:**
- Modify: `frontend/src/components/{FreeBody,PaidBody,Heartbeat,MetricsBar,CorrelationPanel,TimelinePanel,IdentityBand}.tsx`
- Read-only 参考: `frontend/src/pages/DashboardPage.tsx`、`frontend/src/data/demo.ts`

- [ ] **Step 1: 摸清每个组件怎么用 demo 兜底**

Run: `cd /Users/prayer/cy/ops/intel-engine/frontend && grep -rn "from '../data/demo'\|from './data/demo'" src/components src/pages`
然后 Read 每个**在登录后 Dashboard 路径**上的组件(上面 Files 列出的 7 个),确认它们是否把 demo 常量(`INTEL`/`HEARTBEAT`/`METRICS`/`CONCLUSION`/`DECISIONS`/`TL_*`/`SUB`)用作 **props 默认值**(形如 `intel = INTEL`)。
**排除** `HeroShot.tsx`(落地页样板,保留 demo)与仅 `import type { SourceItem }` 的类型引用(`SourcePanel`/`MonitorPulse`)。

- [ ] **Step 2: 按统一模式去兜底 + 加空态**

对每个确认的组件,做两处机械改动:

1. **去掉默认值**:把 `({ intel = INTEL, ... })` 改成 `({ intel, ... })`,并删除该文件对 demo 常量的 `import`(若该 import 仅用于默认值)。
2. **加空态守卫**:在 render 开头,数据为空时返回明确空态,而非渲染假数据。列表型(如 `FreeBody`/`PaidBody` 的 `intel`、`TimelinePanel` 的层数组):

```tsx
if (!intel || intel.length === 0) {
  return <div className="text-[13px] text-muted py-6 text-center">持续监测中，暂无新增</div>
}
```

对象型(如 `Heartbeat` 的 `heartbeat`、`IdentityBand` 的 `SUB`):空时渲染占位文案或 `null`,不落 demo 值——具体按该组件既有结构,保持其外框、只把内容替换为"监测中/暂无"。

- [ ] **Step 3: 确认 DashboardPage 传真实数据**

Read `frontend/src/pages/DashboardPage.tsx`,确认它把 `api_dashboard` 返回的 `intel`/`heartbeat`/`metrics`/`correlation`/`timeline` 作为 props 透传给上述组件(而非让组件自取 demo)。若有缺漏的透传,补上。

- [ ] **Step 4: 构建验证**

Run: `cd /Users/prayer/cy/ops/intel-engine/frontend && npm run build`
Expected: 构建成功,无 TS 报错(未用的 demo import 已删,不触发 `noUnusedLocals`)。
再确认收口生效:
Run: `cd /Users/prayer/cy/ops/intel-engine/frontend && grep -rn "= INTEL\|= HEARTBEAT\|= METRICS\|= CONCLUSION\|= DECISIONS\|= TL_\|= SUB\b" src/components`
Expected: Dashboard 路径组件不再有 demo 常量作默认值（仅 `HeroShot` 等落地页可保留）。

- [ ] **Step 5: 提交**

```bash
git add frontend/src
git commit -m "fix(frontend): Dashboard 路径去 demo 兜底, 空数据走空态"
```

---

## Self-Review(规划者自查)

**1. Spec 覆盖**
- §3.1 `delivery.py` → Task 4 ✓
- §3.2 ingest_daemon 接入 + 真发切换点 → Task 5(`_channels` 注释标明切换点)✓
- §3.3 NEW/ageDays/心跳 + sub_seen 读写 → Task 1(表/助手)+ Task 2(纯函数)+ Task 3(接线)✓
- §3.4 前端 demo 收口(仅 Dashboard 路径,留 HeroShot)→ Task 6 ✓
- §2 `sub_seen` 表 + 复用 `deliveries` → Task 1 + Task 4(建表兜底)✓
- §5 边界(首访不标 NEW / push 失败不写 deliveries / 无 sub_items 心跳"监测中")→ Task 2/4 用例覆盖 ✓

**2. 占位扫描**:无 TBD/TODO;每个代码步给了完整代码;前端 Task 6 因依赖现场文件结构,显式要求"先 Read 再按给定模式改",并给出了空态代码与机械改动规则(非"自行处理")。

**3. 类型/签名一致性**:
- `route_pending(channels, topk=8, subs_path=None, radar_path=None)` 在 Task 4 定义、Task 5 `_deliver` 以 `route_pending(_channels())` 调用、测试以 `route_pending(ch, subs_path=, radar_path=)` 调用 — 一致 ✓
- `_new_and_age(item_ts, prev, now) -> (dict, int)`、`_fmt_ago(ts, now)`、`get_seen(sub_id)`、`set_seen(sub_id, ts)`、`HEARTBEAT_NEXT` 在 Task 1/2 定义,Task 3 按同签名调用 ✓
- `OutboundAlert(title, summary, so_what, source_url, region, score)` 对齐 `engine.py:39` ✓
- `FileChannel(inbox=, outbox_dir=)` 对齐 `channels.py:13` ✓
