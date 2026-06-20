# 投递层接通 + Dashboard 数据变真 设计

> 状态:设计已与用户对齐,待用户复核 → writing-plans。
> 日期:2026-06-21

## 1. 问题与根因

两件事:把"占位"换成"真值",且都建立在**已有抽象**上,不重造。

### 1.1 投递从未端到端跑通(占位 A·推送侧)
- 抽象**已存在**:`Channel` ABC(`engine.py:45`,`receive`/`push`/`capabilities`/`format_alerts`)+ 4 个实现 File/Email/Feishu/微信(`channels.py`);`Engine.run_cycle`(`engine.py:227`)已是"匹配→经各自通道 push→写 `deliveries` 去重"的编排。
- 但生产实时线**不投递**:`ingest_daemon.py:3` 明确"只做内容新鲜度,不做 push";`run.py:16` 只挂了 `FileChannel`(写 `outbox/*.txt`)。
- 且 `deliveries` 表(`engine.py:86-87`,`delivered`/`mark_delivered` 在 `engine.py:145-148`)**生产路径零调用**(休眠)。
- **隐患(必须规避)**:`Engine.match_for_sub`(`engine.py:214`)用 query 向量 @`MATCH_THRESHOLD=0.60`;而生产实时线按**产品锚点** cosine 匹配(`match.match_item_to_subs`,`match.py:27`,复用 `pipeline._filter_decide`)。投递层若重跑 engine 匹配会与生产逻辑打架——**投递候选必须取生产已匹配好的 `sub_items`,不重新匹配**。

### 1.2 Dashboard 多处"看着真、其实写死"(占位 B)
- **NEW/新增 N 条 = 假**:`web.py:661` `"isNew": i < 3`(按循环序号前 3 条),`week_new`(`web.py:675`)随之恒 ≤3。
- **距今天数 = 假**:`web.py:661` `"ageDays": i`(循环序号冒充天数)。
- **心跳日期 = 死写**:`web.py:683` `lastCrawl:"今日"`、`next:"明日 09:00"`。
- **demo 假数据兜底**:`frontend/src/data/demo.ts`(墨西哥鞋类假账号)被组件当默认 props import(`FreeBody`/`PaidBody`/`Heartbeat`/`MetricsBar`/`CorrelationPanel`/`TimelinePanel`/`IdentityBand`/`HeroShot`),API 字段空时会渲染假数据 → 生产穿帮风险。

### 已核实的真值来源(本设计依赖)
- `sub_items(sub_id,item_id,ts)` 的 `ts` **是真实时间**:populate 路径 `pipeline._record_sub_items`(`pipeline.py:22-30`,`now=time.time()`)与实时守护 `match.match_item_to_subs`(`match.py:41`)都写 `now`。
- `deliveries` 表存在、休眠,留给投递层激活。
- `ingest_daemon.main`(`ingest_daemon.py:105-119`)是 `while True` + due 判断;每个 layer 路由后可挂投递步。运行时间只在内存 `last` dict(不持久化)→ 心跳改用 `max(sub_items.ts)`,不引入新 meta 表。

## 2. 数据模型

### 新表(`subs.db`,沿用 `sub_items`/`sub_item_analysis` 的"建表即用"模式)
```sql
CREATE TABLE IF NOT EXISTS sub_seen(
  sub_id TEXT PRIMARY KEY, ts REAL);
```
- `ts` = 该订阅**上次被真正打开 Dashboard** 的时刻。NEW = `sub_items.ts > sub_seen.ts`。
- 选独立侧表而非给 `subs` 加列:避免在 `web.py:27` 自迁移与 `engine.SUBS_MIGRATE`(`engine.py:95`)两处各加一遍 ALTER;与 `sub_items`(`web.py:40` 即建)、`sub_item_analysis`(`analysis.py:74`)一致。

### 复用表(不改 schema)
- `deliveries(sub_id,item_id,ts)`(`engine.py:86-87`)——投递层激活。语义="**推过没**"。
- `sub_seen`——Dashboard 用。语义="**看过没**"。两者**严格分离**,互不污染(收到邮件不消除站内未读,反之亦然)。

## 3. 组件

### 3.1 `delivery.py` — 新增(投递编排器)
单一职责:把"已匹配进 `sub_items` 但未投递"的条目经用户通道推出去。

```
route_pending(channels: dict[str, Channel], topk=8) -> list[(sub_id, n)]:
  for sub in subs(channel='email'):                      # 读 subs.db
    pending = sub_items 中 item_id ∉ deliveries 的条目, 按 ts desc 取 topk
    if not pending: continue
    items = 从 radar.db items 取 title/summary/so_what/source_url/region
    alerts = [OutboundAlert(...) for it in items]         # engine.py:39 现成 dataclass
    ch = channels.get(sub['channel'])                     # 本轮注册 {'email': FileChannel}
    if ch and ch.push(sub['user_addr'], alerts):          # 本轮写 outbox/<email>.txt
        for it in pending: mark_delivered(sub_id, item_id)  # 激活 deliveries
    report.append((sub_id, len(pending)))
  return report
```
- **候选来自 `sub_items`,不重跑匹配**(规避 §1.1 隐患)。去重查 `deliveries`。
- `mark_delivered` 复用 `engine.Store`(或 `delivery.py` 内直连 subs.db 同样 SQL,保持单一库文件)。实现取**直连 subs.db**,与 `match.py`/`pipeline.py` 同风格(不实例化 Store,避免 web/daemon 双实例化 radar.db)。
- push 返回 False(通道失败/干跑无凭证)→**不写 deliveries**,下轮自然重试(沿用 `engine.run_cycle:242-244` 的语义)。
- `summary`/`so_what` 缺失(免费/未富集)→ 仍可投标题级 alert(`OutboundAlert` 允许空 summary)。

### 3.2 `ingest_daemon.py` — 接入投递(实时线触发)
- 顶部构造**渠道注册表**:本轮 `CHANNELS = {'email': FileChannel(inbox='_none', outbox_dir=<BASE>/outbox)}`(`channels.py:10`)。
- `layer_rss`(`:81`)/`layer_official`(`:68`)各自 `process_and_route` 之后,调 `delivery.route_pending(CHANNELS)`,打印投递人次(对齐现有 `[ingest_daemon] ...` 日志风格)。
- **真发切换点(留接口)**:把 `CHANNELS['email']` 换成 `EmailChannel()`(`channels.py:26`,已实现,配 `SMTP_HOST/USER/PASS` env 即真发)。切换 = 改这一行 + 配 env,无其他改动。

### 3.3 `web.py api_dashboard` — NEW/天数/心跳变真
- **读旧 `sub_seen.ts`(prev)**(无行 → prev=None)。
- 每条 intel:
  - `isNew = (prev is not None) and (sub_items_ts[id] > prev)`;首次(prev=None)**一律 False**(老用户首开不满屏 NEW)。
  - `ageDays = floor((now - sub_items_ts[id]) / 86400)`(替 `web.py:661` 的 `i`)。
  - 需把 `sub_items.ts` 读进来:`api_dashboard` 现在只 `SELECT item_id FROM sub_items`(`web.py:644-645`),改为连 `ts` 一起取,建 `{item_id: ts}`。
- `newCount = Σ isNew` → 喂 `metrics` "最新批次"(`web.py:680`)与 `heartbeat.newCount`(`web.py:683`)。
- **心跳变真**(`web.py:683`):`lastCrawl` = `max(sub_items.ts)` 格式化("N 小时前"/"今天 HH:MM");`next` = 按 ingest 节奏(RSS≈20min/DOF≈1h)给"约 N 分钟后",由后端常量算,不死写。
- **算完写回** `sub_seen.ts = now`(`INSERT OR REPLACE`)。**读-改-写在同一请求内,先读后写**。
- `api_customize`(轻量回填)**不**碰 `sub_seen`——只有真进 Dashboard 才算"看过"。

### 3.4 前端 — demo 兜底收口(防穿帮)
- **仅收口"认证后 Dashboard 真实数据路径"组件**:`FreeBody`/`PaidBody`/`Heartbeat`/`MetricsBar`/`CorrelationPanel`/`TimelinePanel`/`IdentityBand`——不再 import `demo.ts` 当默认 props 兜底;改为接受真实(可空)数据,空时渲染明确**空态**("持续监测中,暂无新增")。
- **落地页/营销示例组件(如 `HeroShot`)可保留 demo**:它是首页样板展示,用示例数据合理,不在登录后真实路径上。实现时**逐组件确认角色**,只改 Dashboard 路径上的。
- `demo.ts` 保留(供落地页 + 开发/Storybook),仅从 Dashboard 真实路径移除其作为兜底默认值的用法。
- `api_dashboard` 保证恒返回真实结构(含空数组),前端据此判空。

## 4. 数据流

```
实时摄取(ingest_daemon 每轮):
  crawl → classify 闸门 → ingest(radar.db items) → match_item_to_subs(写 sub_items, 真 ts)
        → delivery.route_pending(CHANNELS):  sub_items ∉ deliveries → push(本轮→outbox) → mark_delivered
        │
用户打开 Dashboard → api_dashboard:
  读 prev=sub_seen.ts → 每条 isNew=(ts>prev)/ageDays=(now-ts)/86400
  → 心跳 lastCrawl=max(ts)/next=节奏 → 写回 sub_seen.ts=now
        │
React: intel[].isNew / ageDays、heartbeat.* 形状不变, 仅来源从写死→真值; 空时走空态(不回退 demo)
```

## 5. 兜底与边界
- 无 `sub_items` 的订阅:newCount=0、`lastCrawl` 空 → 心跳显示"监测中"。
- 首次 `sub_seen` 缺失:NEW 全 False(避免老用户首开满屏 NEW),写入后下次才算增量。
- push 失败/干跑(无凭证):`route_pending` 不写 deliveries,下轮重试;Dashboard NEW 不受影响(走 `sub_seen`,与投递解耦)。
- 多标签页快速刷新:第二次请求 prev 已被第一次推进 → newCount=0(符合"已看过"直觉)。

## 6. 测试
- `delivery.route_pending`(临时 subs.db+radar.db + `FileChannel`):
  - 塞 2 条 sub_items、0 条 deliveries → 投 2 条、写 2 行 deliveries;
  - 再跑一次 → 投 0(幂等);
  - 注入 push 返回 False 的假通道 → 不写 deliveries(下轮可重试)。
- `api_dashboard` NEW/天数(临时库):
  - 构造 sub_items.ts 跨 `sub_seen.ts` 前后 → `newCount` 只数 ts>prev 的;
  - 同 email 二次请求 → newCount=0;
  - `sub_seen` 无行(首访)→ isNew 全 False、且落 `sub_seen` 行;
  - 已知 ts → `ageDays` 天数正确。
- 心跳:`max(sub_items.ts)` 正确;无 sub_items → lastCrawl 空。

## 7. 非目标(YAGNI / 范围边界)
- 不接真实 SMTP/微信/飞书凭证(真发留接口,§3.2 切换点)。
- 不碰支付(占位 A·支付侧保持模拟 `set_tier`/`/api/upgrade`)。
- 不加 `entitlements` 配额列、不解单订阅锁(`web.py:143`)——属后续多档分级。
- 不做站内消息中心/通知表(投递本轮落 `outbox` 即可)。
- 不改 `Engine.match_for_sub` / `run_cycle`(投递层另起,生产匹配仍走 `match.py`)。
- 不动可信度分层、四象限、so_what 来源(§ per-user-item-analysis 已定)。
