# Dashboard 重排「决策流」设计

日期:2026-06-20
状态:已与用户确认,待转实现计划

## 1. 问题

付费 Dashboard 在「关联→当前决策分析」「时间轴→三层政策日历」两轮加厚后变得庞杂:9 个区块视觉权重接近,首屏抓不到重点。用户确认是"整体要重新分层",不是单点问题。

当前 9 区块(自上而下):① 身份条 IdentityBand ② 今日要点 hero TodayBriefing ③ 优先级四象限 PriorityHeatmap ④ 监测脉搏 MonitorPulse ⑤ 现在该做什么·决策×6 CorrelationPanel ⑥ 未来要准备什么·政策日历三层 TimelinePanel ⑦ 控制条+情报流 ControlBar/IntelEntry ⑧ 信源全景 SourcePanel ⑨ 管理需求。

## 2. 关键发现(对抗式审视的代码级结论)

页面里"重要性"是**两路不相干的数据,不是一路被说了三次**:

- `intel[].quadrant`(艾森豪威尔象限,给原始情报分类)→ 驱动 **TodayBriefing(②)** 与 **PriorityHeatmap(③)**。**这两者才是真冗余**(同一份数据)。
- `correlation.decisions[].priority`(AI 生成的决策,高/中高/中/低,与 quadrant **无映射**)→ 驱动 **CorrelationPanel(⑤)**。

推论:任何把"今日要点 hero(quadrant 计数)"与"决策 top 项(priority 排序)"焊进同一个 hero 的做法,都会让标题数字和下面列的决策对不上。三个候选方案都踩了这个坑。修正后的设计据此规避。

另两个发现:
- `correlation`/`timeline` 是异步后生成的,intel 已到但分析未生成的窗口期(约 1–2 分钟,Dashboard 有专门轮询;新付费用户 `upgraded` 态高发)它们为 `null`。让决策成为首屏唯一主体而不处理空态 → 首屏撞空。
- `PaidBody` 的 `onGo`(决策/时间轴"依据"链接点击 → 滚到 feed)是组件内部闭包(`setFilter`/`setHl`/`scrollIntoView`),不是可外部注入的纯函数。把 feed 拆到另一个 tab/容器会切断这个高频闭环或被迫上提状态。

## 3. 设计:单屏「决策流」,宽度跟权重走

不开 tab(保住"点依据核证据"的同屏闭环)。自上而下:

| # | 区块 | 权重 | 内容 |
|---|---|---|---|
| 1 | 身份条 IdentityBand | 次级·薄一行 | 主题 / tier / 管理需求入口(原⑨并入,复用既有 `manageHref`/`customizeHref`) |
| 2 | **今日决策 hero** | **primary,全页唯一深色块** | `correlation.conclusion` 一句结论 + 『共 N 件需立即处理』计数 + CTA「↓ 查看决策」(锚点滚动)。**不重复列决策行**。**空态**:`correlation==null` 时退回四象限快照(复用 TodayBriefing 的 urgent/plan/none 三态文案,只吃 intel,永远可渲染)+「AI 正在生成今日决策…」 |
| 3 | 决策 ∥ 政策日历 | primary / 次级 | **响应式**:宽屏并排、窄屏竖排。左 = CorrelationPanel 完整 6 条决策(`id` 锚点供 hero CTA);右 = TimelinePanel 三层(默认露 ①已生效+②即将生效 top,③趋势折叠) |
| 4 | 四象限热力图 PriorityHeatmap | 次级 | **保留 2×2 可视化**(用户明确要求)。点击筛选下方情报流,保留空态文案与"另有 N 条待分析" |
| 5 | 情报流·证据 ControlBar+IntelEntry | 次级·灰调 | 默认 top 8 + 「展开全部 N 条 ▾」;排序/筛选;决策的"依据"`onGo` 就地滚动到此(同屏,不跳走) |
| 6 | 页脚:监测+信源+管理 | 按需·横向三栏一行 | MonitorPulse 细条 + SourcePanel 折叠 + 管理需求。低权重小块横向配对,压住页面长度 |

视觉权重三档:primary(决策 hero + 决策面板)/ 次级(政策日历、四象限、情报流)/ 按需(页脚)。首屏第一眼必落在"今天先做什么"。

## 4. 三个修正如何落实

1. **hero 不焊两套数据**:hero 只渲染 `correlation.conclusion`(+ 由 decisions 长度算的计数),决策行全部留在区块 3 的 CorrelationPanel。quadrant 那套只活在区块 4 的热力图与 hero 空态兜底里。
2. **空态兜底**:hero 内部按 `correlation` 是否就绪二选一渲染——就绪=结论态;未就绪=四象限快照(沿用 TodayBriefing 三态文案)+生成中。
3. **不开 tab + hero CTA 用锚点**:hero 的「查看决策」是 `scrollIntoView(#decisions)`,不触碰 `PaidBody` 内部 `onGo` 闭包;决策/时间轴的"依据"`onGo` 维持在 PaidBody 内对同屏 feed 的滚动,闭环不破、无需上提状态。

## 5. 组件级改动(数据流不动)

- **Dashboard.tsx**(ready 分支):重排为 IdentityBand → DecisionHero → (决策∥日历 响应式) → PriorityHeatmap → 情报流 → 页脚三栏。`quad` 状态仍是 feed 筛选唯一真源、继续下发,联动零改动。删除原 ②TodayBriefing 独立 hero 槽与原 ⑨ 管理需求独立卡片。
- **新增 DecisionHero 组件**:入参 `conclusion`、`decisions`(算计数)、以及空态所需的 `intel`(或直接复用 TodayBriefing 的三态计算)。深色壳复用现有 `var(--color-night)`/hero 样式。CTA 锚点滚动到 `#decisions`。
- **CorrelationPanel.tsx**:基本不动,外层容器加 `id="decisions"`;参与区块 3 的响应式列。
- **TimelinePanel.tsx**:加本地 `expanded` 控制 ③趋势/超出项的 top-N 截断(已是纯展示组件,加 `slice` 即可);参与响应式列。
- **PaidBody.tsx**:`md:grid-cols-2` 的决策∥时间轴布局改为区块 3 的响应式容器;feed 部分加默认 `slice(0,8)`+展开。`onGo` 维持内部不动。决策行从 hero 移除的工作不涉及 onGo(hero 不带依据链接)。
- **PriorityHeatmap.tsx**:保持 2×2,仅在布局中下移到证据层;`onSelect`/`active` 不变。
- **MonitorPulse.tsx**:加 `variant='strip'` 渲染为页脚细条(与 full 卡片二选一)。
- **SourcePanel.tsx**:页脚中默认折叠(`<details>` 或本地 state)。
- **FreeBody.tsx**:同步骨架(LockMask 打码版),无决策/日历真实内容,沿用简化布局。
- **TodayBriefing.tsx**:不再作为独立区块渲染;其三态文案(urgent/plan/none)与 quadrant 计算逻辑被 DecisionHero 的空态复用(可直接并入 DecisionHero)。

无需后端 / 类型改动(`Decision`/`Quadrant`/`Intel` 与 `quad`/`shown` 链路全部复用)。

## 6. 保留(付费价值不缩水)

6 条决策(优先级/判断/影响/建议动作/依据)、政策日历三层、完整情报流 17–40 条 + 排序筛选、四象限点击筛选联动——内容 100% 保留,只改可见层级与披露时机。

## 7. 验收

- 构建 `npm run build`(tsc -b 全量类型检查)通过。
- 首屏第一视觉落点是今日决策 hero。
- `correlation==null` 窗口(可在富集前打开新订阅复现)hero 不空,显示四象限快照+生成中。
- 决策/时间轴"依据"点击仍在同屏滚动到 feed(不跳走)。
- 四象限点击仍筛选情报流。
- 宽屏决策∥日历并排、窄屏竖排。
- 页脚监测/信源/管理横向一行。
