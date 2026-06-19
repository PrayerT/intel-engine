# 跨境情报雷达 · Dashboard 重设计规范

**版本 1.0 · 2026-06-19**
**方法**:在既有 Apple × Viridian 浅色设计系统(`index.css`)之上做*结构重组 + 质感升级*,不另起设计语言。
**定调**:浅色为主、简报优先。整页 `canvas` 浅底里嵌**唯一一块深色 hero**(墨绿 night)做点睛,呼应分析页的电影感,又把"今日要点"抬成绝对主角。

---

## 0. 复用红线(必须遵守)

1. **沿用既有 token**:颜色一律走 `index.css` `@theme` 的 `--color-*`,**零硬编码 hex**;深色 hero/文字用既有 `--color-night / --color-brandd / --text-primary / --text-secondary`。
2. **唯一强调色 Viridian**:`--color-brand #176B5C`,只做激活/状态/指引,不平铺。
3. **数据只用 `DashboardData` 已有字段**(`api.ts`):`intel[]`(含 `quadrant`)、`heartbeat`、`sources[]`、`metrics[]`、`correlation`、`timeline`、`topic`、`tier`。不臆造新接口。
4. **热力图几何不动**:`PriorityHeatmap` 只改观感与排布位置,点击筛选 feed 的联动(`active/onSelect`)保持。
5. **可复用组件不重写**:`PaidBody / FreeBody / CorrelationPanel / TimelinePanel / SourcePanel / ControlBar / TrustMeter / LockMask / UpgradeCTA` 复用,仅按需精修质感。

---

## 1. 新增 Token(追加到 `index.css` `@theme` 后的 `:root`,浅色专用)

```css
/* ─ 浅色 Elevation(染 ink 色相 rgba(19,33,30,…),禁纯黑)─ */
--elev-1: 0 1px 2px rgba(19,33,30,.05), 0 1px 1px rgba(19,33,30,.03);
--elev-2: 0 4px 14px rgba(19,33,30,.07), 0 2px 4px rgba(19,33,30,.04);
--elev-3: 0 14px 40px rgba(19,33,30,.10), 0 4px 10px rgba(19,33,30,.05);
/* ─ Hero 深色简报带的顶光 ─ */
--hero-toplight: radial-gradient(ellipse 70% 60% at 18% -10%, rgba(79,179,158,.16) 0%, transparent 62%);
```

圆角:卡片统一 `14px`(沿用现 `rounded-[12/14px]` 习惯,本次统一为 **14px** 主卡、`10px` 内元素、`full` 胶囊/徽标)。
间距:section 之间 `≥28px`,卡内 padding `≥18px`,簇内 `≥12px`。

---

## 2. 结构(替换现 `Dashboard.tsx` 的竖直堆叠)

容器 `max-w-[1200px] mx-auto px-6`,垂直节奏如下:

```
Header(onLight)
① 身份条(紧凑)
② HERO「今日要点」简报带      ← 唯一深色块
③ 分诊 + 脉搏(并排两列)
④ [付费] 关联分析 ∥ 时间轴 / [免费] 两张 LockMask
⑤ 情报流(控制条 + feed,象限筛选联动)
⑥ 信源全景 + 需求管理(页脚区)
```

---

## 3. ① 身份条(紧凑)

- 单行:左 `● 你的情报雷达` (mono 12px brand 点) + `{topic}` H1(disp 26–28px semibold,比旧 30px 略收)+ `[专业版/免费版]` 徽标。
- 右侧轻动作(替代旧右栏整卡):`管理需求 ↗` · `切换账号 ↗`(`text-muted hover:text-ink`)。
- 上下 padding:`pt-7 pb-3`。

## 4. ② HERO「今日要点」简报带(本次核心新增)

- 容器:`bg --color-night` + `--hero-toplight` 顶光 + `border 1px rgba(79,179,158,.22)` + `--elev-3` + `rounded-[14px]` + 顶部 inset 高光 `inset 0 1px 0 rgba(255,255,255,.06)`;左侧 **3px Viridian 竖条**(`--color-brandd`,上下渐隐)。padding `20–24px`。
- 头部:`◆ 今日要点 · 共 {N} 条需立即处理`(N = `intel` 中 `quadrant==='重要紧急'` 计数)。`◆` 与标题用 `--color-brandd`;副标题 `--text-secondary`。右上:`自上次新增 {heartbeat.newCount} 条`(amber)+ `查看全部 →`(点击 = `onSelect('重要紧急')` 并锚到 ⑤)。
- 列表:取该象限按 `ageDays` 升序前 **3** 条,每行:`类别 chip`(深色描边 `rgba(255,255,255,.10)` + `--text-secondary`)· **标题**(`--text-primary` 15px semibold,hover `--color-brandd`)· `TrustMeter`(暗底变体)· `ageLabel`(mono `--text-tertiary`)。行间 `divide-y rgba(255,255,255,.07)`。
- **降级路径**:
  - N=0 但有重要不紧急:平静态——`◆ 暂无需立即处理`,副"{M} 条重要待规划",列重要不紧急前 3(同排版,点击跳该象限)。
  - 完全无分类情报:`◆ 优先级分析将在下次抓取后生效`,引导文案,不列条目。
- 动效:整带 `.rise`;内部 3 行 stagger(`animation-delay` 80ms 递增),`prefers-reduced-motion` 降级(沿用全局规则)。

## 5. ③ 分诊 + 脉搏(并排)

`grid grid-cols-1 lg:grid-cols-[1fr_minmax(300px,360px)] gap-6`:

- **左 · 优先级 2×2 热力图**:复用 `PriorityHeatmap`,卡壳改 `--elev-1` + `rounded-[14px]`;cell 绿色密度着色与点击联动不变。从主列原位提到此处,与右侧脉搏平排。
- **右 · 监测脉搏面板(新增 `MonitorPulse`,合并 `Heartbeat` + `MetricsBar`)**:
  - 容器 `bg-surface border-line --elev-1 rounded-[14px] p-[18px]`,顶部 `●live 监测中`(`pulse-dot` 绿点)+ `上次/下次复爬`(mono)。
  - **信源分层点阵**:官方/权威/地方/自媒体,各一行小圆点(用 `--color-toff/tauth/tlocal/tself` 语义色)+ 计数(来自 `sources` 按 tier 聚合;无 sources 用 `heartbeat.official/authoritative`)。
  - **[付费] 获得感数字**:渲染 `metrics[]`,`useCountUp` 保留,2 列紧凑;`accent` 项用 `--color-amber`。
  - 底部:`查看全部 {sources.length} 个信源 →` 锚到 ⑥。
  - 免费 tier 不显 metrics 段,其余照常。

## 6. ④ 关联分析 ∥ 时间轴

- 付费:复用 `PaidBody` 里的 `CorrelationPanel ∥ TimelinePanel` 2-col(从 `PaidBody` 抽出到 Dashboard 顶层编排,使其位于 feed 之上、分诊之下);卡片改 `--elev-1 rounded-[14px]`。
- 免费:复用 `FreeBody` 的两张 `LockMask` 升级卡。
- **重构说明**:`PaidBody/FreeBody` 拆分——分析行上移由 Dashboard 编排,`PaidBody/FreeBody` 仅保留"控制条 + feed"(及免费的 chips/CTA)。保持组件内 props 接口兼容。

## 7. ⑤ 情报流

- 控制条:`ControlBar` 复用;左侧加**当前筛选态**——选中象限时显示 `筛选:{象限} ✕`(点击 `onSelect(null)` 清除),与热力图双向一致。
- feed:`IntelEntry` 精修(见 §9)。

## 8. ⑥ 信源全景 + 需求管理(页脚区)

`grid grid-cols-1 lg:grid-cols-[1fr_300px] gap-6 pb-16`,`id="sources"`:
- 左:`SourcePanel`(全量 sources)。
- 右:「管理我的需求」CTA 卡——简述 + `管理我的需求 →` 幽灵按钮(复用现样式)。

## 9. 组件质感精修

- **IntelEntry**:类别 chip 保留;**象限色点**(重要紧急=brand 实心 / 重要不紧急=brand 描边 / 其余=faint)置于行首元信息区;标题 hover `text-brand`;`--elev` 不用于行(行靠 `divide-y` 分隔),但 `highlighted` 态底色保留;整组首屏 `.rise`。
- **PriorityHeatmap**:仅卡壳 elevation/radius 统一,内部 2×2 不动。
- **TrustMeter**:新增可选 `onDark` 变体供 hero 用(暗底提亮),不影响浅底默认。

## 10. 状态一致性(全部重做以贴合新语言)

- **未登录 / 加载 / 加载失败 / 未订阅**:沿用 `Notice` 居中卡,字体/按钮风格统一。
- **抓取中(populating)**:`身份条` + 居中 `Notice`(pulse),不渲染 ②–⑥。
- **无情报(intel 为空)**:身份条 + 脉搏面板(让"在监测"可见)+ 居中"未发现可用情报"引导卡;不渲染 hero/热力图/feed。

## 11. Do's & Don'ts

**Do's**
1. 颜色全走 token,零硬编码 hex。
2. 全页唯一深色块 = ② hero;其余浅色卡靠 `--elev-*` 分级阴影 + 留白建立层级,不靠堆灰线。
3. Viridian 只做激活/状态/指引(点、竖条、徽标、链接、hover)。
4. mono 只给机器元信息(复爬时间、计数、ageLabel、信源域名)。
5. 圆角:主卡 14 / 内元素 10 / 胶囊 full。
6. 阴影染 ink 色相 `rgba(19,33,30,…)`,禁纯黑。
7. 入场 `.rise` + hero 内 stagger;`prefers-reduced-motion` 全量降级。
8. hero 大 N(重要紧急很多)只列 top3 + "共 N 条",不铺满。

**Don'ts**
1. 禁第二强调色(蓝/紫/粉/青);amber 仅"新增/获得感"语义,tier 色仅信源分层。
2. 深色块禁滥用——除 ② hero 外其余区一律浅色。
3. feed 行禁加卡片阴影(靠 divider 分隔,避免"卡片海")。
4. 禁把指标做回扁平四宫格;必须并入脉搏面板的图形化表达。
5. 移动端禁横向溢出;分诊/分析/页脚的并排在 `<lg` 一律单列堆叠。
