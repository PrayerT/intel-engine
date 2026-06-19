# Dashboard 重排「决策流」实现计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 把付费 Dashboard 从 9 个等权区块重排为"决策流"——决策结论 hero 领头、四象限保留、决策∥政策日历响应式、证据/信源/监测降为次级与按需。

**Architecture:** 单屏纵向、不开 tab(保住"点依据核证据"的同屏闭环)。新增 `DecisionHero`(只吃 priority 一套数据,异步空态退回四象限快照);`PaidBody`/`FreeBody` 收纳"决策∥日历 + 四象限 + 情报流"三区块,使决策/时间轴的 `onGo` 闭环维持组件内部不上提;`MonitorPulse`/`SourcePanel` 降为页脚细条/折叠。后端与类型零改动。

**Tech Stack:** React 19 + TypeScript + Vite + Tailwind v4。无单测框架——每个任务的验证门是 `npm run build`(`tsc -b` 全量类型检查)+ 明确可视/行为验收 + 提交。

**关键约束(来自对抗式审视的代码级发现,实现时必须守住):**
1. `intel[].quadrant`(艾森豪威尔象限)与 `correlation.decisions[].priority`(高/中高/中/低)是两套无映射的数据。hero 只能用其一:用 `correlation`(priority);quadrant 那套留在四象限热力图 + hero 空态兜底。**禁止把象限计数当 hero 标题、决策项当 hero 正文焊在一起。**
2. `correlation`/`timeline` 异步生成,约 1–2 分钟为 `null`(`Dashboard.tsx` 有轮询)。hero 必须有空态兜底,不能空屏。
3. `PaidBody` 的 `onGo`(依据→滚 feed)是组件内部闭包;决策/时间轴/feed 必须留在同一组件内,`onGo` 不上提。

---

## File Structure

- **Create** `frontend/src/components/DecisionHero.tsx` — ② 今日决策 hero。就绪=结论+需立即处理计数+CTA(锚 `#decisions`);未就绪=退回 `TodayBriefing` 四象限快照+生成中提示。
- **Modify** `frontend/src/components/MonitorPulse.tsx` — 加 `variant?: 'full' | 'strip'`,strip=页脚细条。
- **Modify** `frontend/src/components/SourcePanel.tsx` — 加 `collapsible?: boolean`,折叠到 `<details>`。
- **Modify** `frontend/src/components/PaidBody.tsx` — 收纳 ③决策∥日历(响应式)+ ④四象限 + ⑤情报流(默认 top8+展开);内部按 `quad` 过滤 feed;`onGo` 不变。
- **Modify** `frontend/src/components/FreeBody.tsx` — 同步骨架:四象限 + feed 按 `quad` 过滤(锁区保持 LockMask)。
- **Modify** `frontend/src/pages/Dashboard.tsx` — ready 分支重排为 身份条 → DecisionHero → Body → 页脚(监测 strip ∥ 信源折叠);删除原顶部 四象限∥脉搏 grid、原 `TodayBriefing` 槽、原 `#sources` 的 信源∥管理 grid 与独立管理卡(管理入口由 `IdentityBand` 的 `manageHref` 承担)。

无后端 / 类型文件改动(`Decision`/`Quadrant`/`Intel`/`TimelineNode` 与 `quad` 链路全部复用)。

---

## Task 1: 新增 DecisionHero 组件

**Files:**
- Create: `frontend/src/components/DecisionHero.tsx`

- [ ] **Step 1: 创建组件**(深色壳样式 1:1 复用 `TodayBriefing` 已验证的 `var(--color-night)`/`--hero-toplight`/`--elev-3`;空态委托 `TodayBriefing`)

```tsx
import { ArrowRight } from '@phosphor-icons/react'
import type { Decision, Intel, Quadrant } from '../types'
import { TodayBriefing } from './TodayBriefing'

const URGENT = new Set<Decision['priority']>(['高', '中高'])

/** ② 今日决策 hero —— 全页唯一深色块。
 * 就绪(correlation 已生成)= 结论 + 需立即处理计数 + 「查看决策」CTA(锚到 #decisions)。
 * 未就绪(correlation==null,约 1-2 分钟富集窗口)= 退回四象限快照(TodayBriefing)+ 生成中提示,永不空屏。 */
export function DecisionHero({
  correlation,
  intel,
  newCount = 0,
  onSelect,
  onJumpDecisions,
  onJumpFeed,
}: {
  correlation: { conclusion: string; decisions: Decision[] } | null
  intel: Intel[]
  newCount?: number
  onSelect: (q: Quadrant) => void
  onJumpDecisions: () => void
  onJumpFeed?: () => void
}) {
  const decisions = correlation?.decisions ?? []
  const ready = !!correlation && decisions.length > 0

  if (!ready) {
    return (
      <div>
        <TodayBriefing intel={intel} newCount={newCount} onSelect={onSelect} onJump={onJumpFeed} />
        <p className="text-[11.5px] text-muted mt-2 pl-1">
          <span className="text-brand">●</span> AI 正在生成今日决策(摘要 / 关联 / 时间轴),约 1–2 分钟,本页自动更新。
        </p>
      </div>
    )
  }

  const urgentN = decisions.filter((d) => URGENT.has(d.priority)).length

  return (
    <section
      className="relative overflow-hidden rounded-[14px] px-6 py-6 rise"
      style={{
        background: 'var(--color-night)',
        backgroundImage: 'var(--hero-toplight)',
        border: '1px solid var(--border-brand)',
        boxShadow: 'var(--elev-3)',
      }}
    >
      <span className="absolute inset-x-0 top-0 h-px" style={{ background: 'rgba(255,255,255,.07)' }} />
      <span
        className="absolute left-0 top-5 bottom-5 w-[3px] rounded-full"
        style={{ background: 'linear-gradient(180deg, transparent, var(--color-brandd) 22%, var(--color-brandd) 78%, transparent)' }}
      />
      <div className="relative pl-3">
        <div className="flex items-start justify-between gap-4 mb-3">
          <div className="min-w-0">
            <div className="font-mono text-[12px] flex items-center gap-2" style={{ color: 'var(--color-brandd)' }}>
              <span>◆</span> 今日决策
            </div>
            <h2 className="font-disp text-[20px] font-semibold tracking-tight mt-1.5" style={{ color: 'var(--text-primary)' }}>
              {urgentN > 0
                ? (<>共 <span style={{ color: 'var(--color-brandd)' }}>{urgentN}</span> 件需立即处理</>)
                : (<>暂无需立即处理 · {decisions.length} 件待规划</>)}
            </h2>
          </div>
          <div className="flex flex-col items-end gap-1.5 shrink-0">
            {newCount > 0 && (
              <span className="text-[12px] font-medium whitespace-nowrap" style={{ color: 'var(--color-amber)' }}>
                自上次新增 {newCount} 条
              </span>
            )}
            <button
              onClick={onJumpDecisions}
              className="inline-flex items-center gap-1 text-[12.5px] font-medium cursor-pointer hover:opacity-80"
              style={{ color: 'var(--color-brandd)' }}
            >
              查看决策 <ArrowRight size={13} weight="bold" />
            </button>
          </div>
        </div>
        <p className="text-[13.5px] max-w-[68ch] leading-relaxed" style={{ color: 'var(--text-secondary)' }}>
          {correlation!.conclusion}
        </p>
      </div>
    </section>
  )
}
```

- [ ] **Step 2: 类型检查**

Run: `cd /Users/prayer/cy/ops/intel-engine/frontend && npm run build`
Expected: PASS(暂无人引用 DecisionHero,只验证组件本身无类型错误)

- [ ] **Step 3: 提交**

```bash
cd /Users/prayer/cy/ops/intel-engine
git add frontend/src/components/DecisionHero.tsx
git commit -m "feat(dashboard): 新增 DecisionHero(决策结论 hero + 异步空态兜底)"
```

---

## Task 2: MonitorPulse 加 strip 变体

**Files:**
- Modify: `frontend/src/components/MonitorPulse.tsx`(在 props 解构加 `variant`,在 `tierCounts`/`hasSourceList` 计算之后、`return` 之前插入 strip 分支)

- [ ] **Step 1: props 加 variant**

把签名

```tsx
export function MonitorPulse({
  heartbeat,
  sources = [],
  metrics = [],
  tier,
  onViewSources,
}: {
  heartbeat?: HeartbeatData
  sources?: SourceItem[]
  metrics?: Metric[]
  tier: 'free' | 'paid'
  onViewSources?: () => void
}) {
```

改为

```tsx
export function MonitorPulse({
  heartbeat,
  sources = [],
  metrics = [],
  tier,
  onViewSources,
  variant = 'full',
}: {
  heartbeat?: HeartbeatData
  sources?: SourceItem[]
  metrics?: Metric[]
  tier: 'free' | 'paid'
  onViewSources?: () => void
  variant?: 'full' | 'strip'
}) {
```

- [ ] **Step 2: 插入 strip 分支**(紧接 `const tierCounts = ...` 那段之后、现有 `return (` 之前加入)

```tsx
  if (variant === 'strip') {
    return (
      <div className="bg-surface border border-line rounded-[12px] px-4 py-3 flex flex-wrap items-center gap-x-5 gap-y-2" style={{ boxShadow: 'var(--elev-1)' }}>
        <span className="flex items-center gap-2 text-[12.5px]">
          <span className="w-[7px] h-[7px] rounded-full bg-brand pulse-dot shrink-0" />
          <b className="text-ink font-semibold">监测中</b>
        </span>
        {heartbeat && (
          <span className="text-[12px] text-muted">
            上次复爬 <span className="font-mono tabular-nums text-ink">{heartbeat.lastCrawl}</span>
            {' · '}下次 ~<span className="font-mono tabular-nums text-ink">{heartbeat.next}</span>
          </span>
        )}
        <span className="flex items-center gap-3 text-[12px]">
          {tierCounts.map((t) => (
            <span key={t.key} className="flex items-center gap-1.5 text-muted">
              <span className="w-2 h-2 rounded-full shrink-0" style={{ background: t.color, border: '1px solid rgba(19,33,30,.10)' }} />
              {t.label} <span className="font-mono tabular-nums text-ink">{t.n}</span>
            </span>
          ))}
        </span>
        {hasSourceList && (
          <button onClick={onViewSources} className="ml-auto text-[12px] text-brand font-medium cursor-pointer hover:text-brandh">
            查看全部 {sources.length} 个信源 →
          </button>
        )}
      </div>
    )
  }
```

- [ ] **Step 3: 类型检查**

Run: `cd /Users/prayer/cy/ops/intel-engine/frontend && npm run build`
Expected: PASS

- [ ] **Step 4: 提交**

```bash
cd /Users/prayer/cy/ops/intel-engine
git add frontend/src/components/MonitorPulse.tsx
git commit -m "feat(dashboard): MonitorPulse 加 strip 细条变体(页脚用)"
```

---

## Task 3: SourcePanel 加 collapsible

**Files:**
- Modify: `frontend/src/components/SourcePanel.tsx`

- [ ] **Step 1: 抽出列表为 const 并加 collapsible 分支**(整体替换组件函数体)

```tsx
/** 监测信源面板:展示 AI 发现的信源 + 可信度分层 + RSS(实时)标记。collapsible=折叠到 <details>(页脚用)。 */
export function SourcePanel({ sources, title = '监测信源', collapsible = false }: { sources: SourceItem[]; title?: string; collapsible?: boolean }) {
  if (!sources.length) return null
  const list = (
    <div className="divide-y divide-line">
      {sources.map((s) => {
        const m = TIER_META[s.tier]
        return (
          <div key={s.domain} className="py-2.5 flex items-center gap-2.5">
            <span className="w-1.5 h-1.5 rounded-full shrink-0" style={{ background: m.color }} />
            <div className="min-w-0 flex-1">
              <div className="text-[13px] text-ink truncate leading-tight">{s.name}</div>
              <div className="font-mono text-[10.5px] text-faint truncate">{s.domain}</div>
            </div>
            {s.rss && (
              <span className="inline-flex items-center gap-1 text-brand shrink-0" title="有 RSS · 实时监测">
                <Rss size={11} weight="bold" />
              </span>
            )}
            <span className="text-[10.5px] font-mono shrink-0 w-9 text-right" style={{ color: m.color }}>
              {m.label}
            </span>
          </div>
        )
      })}
    </div>
  )

  if (collapsible) {
    return (
      <details className="bg-surface border border-line rounded-[14px] p-4">
        <summary className="flex items-center justify-between cursor-pointer list-none">
          <span className="font-mono text-[11px] text-faint tracking-wide">{title}</span>
          <span className="font-mono text-[11px] text-faint tabular-nums">{sources.length} ▾</span>
        </summary>
        <div className="mt-3">{list}</div>
      </details>
    )
  }

  return (
    <div className="bg-surface border border-line rounded-[14px] p-4">
      <div className="flex items-center justify-between mb-3">
        <span className="font-mono text-[11px] text-faint tracking-wide">{title}</span>
        <span className="font-mono text-[11px] text-faint tabular-nums">{sources.length}</span>
      </div>
      {list}
    </div>
  )
}
```

- [ ] **Step 2: 类型检查**

Run: `cd /Users/prayer/cy/ops/intel-engine/frontend && npm run build`
Expected: PASS

- [ ] **Step 3: 提交**

```bash
cd /Users/prayer/cy/ops/intel-engine
git add frontend/src/components/SourcePanel.tsx
git commit -m "feat(dashboard): SourcePanel 加 collapsible 折叠态(页脚用)"
```

---

## Task 4: PaidBody 收纳「决策∥日历 + 四象限 + 情报流」

**Files:**
- Modify: `frontend/src/components/PaidBody.tsx`(整体替换,保留顶部 `Pending` 小组件)

说明:`intel` 改为"全部情报"(不再由 Dashboard 预过滤);新增 `quad`/`onQuad`,内部渲染四象限并按 `quad` 过滤 feed;feed 默认只露 8 条 + 展开;`onGo` 闭环维持内部,额外 `setExpanded(true)` 确保被引用条目已渲染。

- [ ] **Step 1: 替换 PaidBody**

```tsx
import { useMemo, useState } from 'react'
import { CorrelationPanel } from './CorrelationPanel'
import { TimelinePanel } from './TimelinePanel'
import { PriorityHeatmap } from './PriorityHeatmap'
import { ControlBar } from './ControlBar'
import type { SortKey, FilterKey } from './ControlBar'
import { IntelEntry } from './IntelEntry'
import { INTEL } from '../data/demo'
import type { Intel, Decision, TimelineNode, TimelineTrend, Quadrant } from '../types'

const FEED_PREVIEW = 8

function Pending({ title, note }: { title: string; note: string }) {
  return (
    <div className="bg-surface border border-line rounded-[12px] p-[18px]" style={{ boxShadow: '0 1px 2px rgba(19,33,30,.04)' }}>
      <h4 className="font-disp text-[13px] font-semibold mb-2.5 flex items-center gap-2">
        <span className="text-brand">◆</span> {title}
      </h4>
      <div className="text-[12.5px] text-muted bg-canvas rounded-[8px] px-3 py-2.5">{note}</div>
    </div>
  )
}

/** 付费视图主体:③ 决策 ∥ 政策日历(响应式) → ④ 四象限分诊 → ⑤ 情报流(证据)。
 * onGo(依据→滚 feed)闭环维持组件内部,不上提。 */
export function PaidBody({
  intel = INTEL,
  correlation,
  timeline,
  quad = null,
  onQuad,
}: {
  intel?: Intel[]
  correlation?: { conclusion: string; decisions: Decision[] } | null
  timeline?: { trajectory: string; effective: TimelineNode[]; upcoming: TimelineNode[]; trends: TimelineTrend[] } | null
  quad?: Quadrant | null
  onQuad?: (q: Quadrant | null) => void
}) {
  const [sort, setSort] = useState<SortKey>('age')
  const [filter, setFilter] = useState<FilterKey>('all')
  const [hl, setHl] = useState<string | null>(null)
  const [expanded, setExpanded] = useState(false)

  const shown = useMemo(() => (quad ? intel.filter((it) => it.quadrant === quad) : intel), [intel, quad])
  const list = useMemo(() => {
    const arr = shown.filter((it) => filter === 'all' || it.tier >= 3)
    return [...arr].sort((a, b) => (sort === 'age' ? a.ageDays - b.ageDays : b.tier - a.tier))
  }, [sort, filter, shown])
  const visible = expanded ? list : list.slice(0, FEED_PREVIEW)

  const onGo = (id: string) => {
    setFilter('all')
    setExpanded(true)   // 被引用条目可能在折叠区,先展开再滚
    setHl(id)
    setTimeout(() => document.getElementById(id)?.scrollIntoView({ behavior: 'smooth', block: 'center' }), 0)
    setTimeout(() => setHl(null), 1600)
  }

  return (
    <div className="space-y-6">
      {/* ③ 决策 ∥ 政策日历(窄屏竖排 / 宽屏并排) */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div id="decisions" style={{ scrollMarginTop: '70px' }}>
          {correlation ? (
            <CorrelationPanel onGo={onGo} conclusion={correlation.conclusion} decisions={correlation.decisions} />
          ) : (
            <Pending title="现在该做什么 · 当前风险与动作" note="AI 正在生成当前决策分析,约 1–2 分钟…本页稍后自动更新。" />
          )}
        </div>
        {timeline ? (
          <TimelinePanel onGo={onGo} trajectory={timeline.trajectory} effective={timeline.effective} upcoming={timeline.upcoming} trends={timeline.trends} />
        ) : (
          <Pending title="未来要准备什么 · 政策日历" note="AI 正在生成未来决策时间轴,约 1–2 分钟…本页稍后自动更新。" />
        )}
      </div>

      {/* ④ 四象限分诊(保留 2×2,点击筛选下方情报流) */}
      {onQuad && <PriorityHeatmap intel={intel} active={quad} onSelect={onQuad} />}

      {/* 当前象限筛选态 */}
      {quad && (
        <div className="flex items-center gap-2 text-[12.5px]">
          <span className="text-muted">筛选:</span>
          <span className="inline-flex items-center gap-2 rounded-full px-3 py-1 font-medium" style={{ background: 'rgba(23,107,92,.08)', color: 'var(--color-brand)' }}>
            {quad} · {list.length} 条
            <button onClick={() => onQuad?.(null)} className="cursor-pointer hover:opacity-70" aria-label="清除筛选">✕</button>
          </span>
        </div>
      )}

      {/* ⑤ 情报流 · 证据(默认 top8 + 展开) */}
      <div id="feed" style={{ scrollMarginTop: '70px' }}>
        <ControlBar sort={sort} setSort={setSort} filter={filter} setFilter={setFilter} count={list.length} />
        <div>
          {visible.map((it) => (
            <IntelEntry key={it.id} it={it} highlighted={hl === it.id} />
          ))}
        </div>
        {list.length > FEED_PREVIEW && (
          <button onClick={() => setExpanded((v) => !v)} className="mt-2 w-full text-center text-[12.5px] text-brand font-medium cursor-pointer py-2 border border-line rounded-[10px] hover:border-brand">
            {expanded ? '收起' : `展开全部 ${list.length} 条 ▾`}
          </button>
        )}
      </div>
    </div>
  )
}
```

- [ ] **Step 2: 类型检查**(此时 Dashboard 仍传旧 props,会报类型错——属预期,Task 6 修复;先单独确认 PaidBody 本身无错可临时跳过,直接进 Task 5/6 后统一 build)

Run: `cd /Users/prayer/cy/ops/intel-engine/frontend && npm run build`
Expected: 可能在 `Dashboard.tsx` 处报 `PaidBody` props 不匹配——预期,Task 6 修。PaidBody 文件本身无错。

- [ ] **Step 3: 提交**

```bash
cd /Users/prayer/cy/ops/intel-engine
git add frontend/src/components/PaidBody.tsx
git commit -m "feat(dashboard): PaidBody 收纳 决策∥日历+四象限+情报流, feed 折叠"
```

---

## Task 5: FreeBody 同步骨架(四象限 + feed 过滤)

**Files:**
- Modify: `frontend/src/components/FreeBody.tsx`

- [ ] **Step 1: 替换 FreeBody**(锁区 LockMask 保持;加四象限与 quad 过滤,签名与 PaidBody 对齐)

```tsx
import { useMemo } from 'react'
import { CorrelationPanel } from './CorrelationPanel'
import { TimelinePanel } from './TimelinePanel'
import { PriorityHeatmap } from './PriorityHeatmap'
import { IntelEntry } from './IntelEntry'
import { LockMask } from './LockMask'
import { UpgradeCTA } from './UpgradeCTA'
import { INTEL } from '../data/demo'
import type { Intel, Quadrant } from '../types'

/** 免费视图主体:锁区样品 + 四象限分诊 + 标题级 feed(按 quad 过滤) + 升级 CTA。 */
export function FreeBody({
  intel = INTEL,
  quad = null,
  onQuad,
}: {
  intel?: Intel[]
  quad?: Quadrant | null
  onQuad?: (q: Quadrant | null) => void
}) {
  const shown = useMemo(() => (quad ? intel.filter((it) => it.quadrant === quad) : intel), [intel, quad])
  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <LockMask title="升级解锁 · 当前风险与动作">
          <CorrelationPanel onGo={() => {}} />
        </LockMask>
        <LockMask title="升级解锁 · 政策日历">
          <TimelinePanel onGo={() => {}} />
        </LockMask>
      </div>

      {onQuad && <PriorityHeatmap intel={intel} active={quad} onSelect={onQuad} />}

      <div>
        <div className="flex items-center justify-between border-b border-line pb-2 mb-1">
          <span className="text-[13px] font-semibold">情报流 · 标题级预览</span>
          <span className="font-mono text-[12px] text-faint tabular-nums">{shown.length} 条</span>
        </div>
        <div>
          {shown.map((it) => (
            <IntelEntry key={it.id} it={it} free />
          ))}
        </div>
        <p className="text-[12px] text-faint mt-3">以上为标题级预览。完整摘要、可信度排序、关联与时间轴为专业版内容。</p>
      </div>

      <UpgradeCTA />
    </div>
  )
}
```

- [ ] **Step 2: 提交**(build 在 Task 6 后统一跑)

```bash
cd /Users/prayer/cy/ops/intel-engine
git add frontend/src/components/FreeBody.tsx
git commit -m "feat(dashboard): FreeBody 同步骨架(四象限+feed 过滤)"
```

---

## Task 6: Dashboard ready 分支重排 + 接线

**Files:**
- Modify: `frontend/src/pages/Dashboard.tsx`

- [ ] **Step 1: 改 import**

把

```tsx
import { TodayBriefing } from '../components/TodayBriefing'
import { MonitorPulse } from '../components/MonitorPulse'
import { PriorityHeatmap } from '../components/PriorityHeatmap'
```

改为

```tsx
import { DecisionHero } from '../components/DecisionHero'
import { MonitorPulse } from '../components/MonitorPulse'
```

(删除 `TodayBriefing`、`PriorityHeatmap` 的直接导入——前者并入 DecisionHero,后者移入 Body)

- [ ] **Step 2: 删除 `shown` 派生变量**

删除这一行(约在 `hasIntel` 附近):

```tsx
  const shown = quad ? intelAll.filter((it) => it.quadrant === quad) : intelAll   // 象限筛选后的情报流
```

(过滤已移入 Body;后文不再引用 `shown`)

- [ ] **Step 3: 替换 ready 分支里 `hasIntel ? (...)` 的整段主体**

把当前 `{hasIntel ? (` 到其对应 `) : (` 之间的**付费/免费主体那一支**(即含 `TodayBriefing` / `PriorityHeatmap+MonitorPulse` grid / 象限 chip / `#feed` PaidBody / `#sources` grid 的整块 `<div className="space-y-7 pb-16"> ... </div>`)整体替换为:

```tsx
              <div className="space-y-7 pb-16">
                {/* ② 今日决策 hero */}
                <DecisionHero
                  correlation={data.correlation ?? null}
                  intel={intelAll}
                  newCount={data.heartbeat?.newCount || 0}
                  onSelect={setQuad}
                  onJumpDecisions={() => scrollTo('decisions')}
                  onJumpFeed={goFeed}
                />

                {/* ③④⑤ 决策∥日历 + 四象限 + 情报流(同屏,onGo 闭环内置) */}
                {tier === 'paid'
                  ? <PaidBody intel={intelAll} correlation={data.correlation} timeline={data.timeline} quad={quad} onQuad={setQuad} />
                  : <FreeBody intel={intelAll} quad={quad} onQuad={setQuad} />}

                {/* ⑥ 页脚:监测细条 ∥ 信源折叠(按需) */}
                <div id="sources" style={{ scrollMarginTop: '70px' }} className="grid grid-cols-1 lg:grid-cols-2 gap-4 items-start">
                  <MonitorPulse variant="strip" heartbeat={data.heartbeat} sources={data.sources} metrics={data.metrics} tier={tier} onViewSources={goSources} />
                  <SourcePanel sources={data.sources || []} title="监测信源 · 全部" collapsible />
                </div>
              </div>
```

(`IdentityBand` 行保持不变——它已带 `manageHref={customizeHref}`,承担"管理需求"入口,故原独立管理卡片删除。`scrollTo`/`goFeed`/`goSources`/`customizeHref`/`quad`/`setQuad` 均沿用现有定义。)

- [ ] **Step 4: 全量类型检查 + 构建**

Run: `cd /Users/prayer/cy/ops/intel-engine/frontend && npm run build`
Expected: PASS,无 TS 错误,产出新 bundle。若报 `SourcePanel`/`MonitorPulse` 未导入,确认 Dashboard 顶部仍有 `import { SourcePanel } from '../components/SourcePanel'`(原有)与 Step 1 的 `MonitorPulse`。

- [ ] **Step 5: 本地视觉验收**(`npm run dev`,用 `?email=test@test.com`)

逐项确认:
1. 首屏第一视觉落点是深色「今日决策」hero,显示 `conclusion` 一句 + "共 N 件需立即处理" + "查看决策"。
2. 点 hero「查看决策」平滑滚到决策面板(`#decisions`)。
3. 宽屏:决策与政策日历并排;窄屏(<1024px):竖排。
4. 四象限 2×2 在政策日历之下、情报流之上;点象限筛选 feed,顶部出现筛选 chip。
5. 决策/时间轴里点「依据」→ 平滑滚到 feed 并高亮该条(不跳走)。
6. 情报流默认 ≤8 条,"展开全部 N 条"可展开/收起。
7. 页脚:监测细条 + 信源(折叠,点开展开)。
8. 模拟空态(可临时把 `data.correlation` 传 `null`,或对未富集订阅):hero 退回「今日要点」四象限快照 + "AI 正在生成今日决策…",不空屏。验后还原。

- [ ] **Step 6: 提交**

```bash
cd /Users/prayer/cy/ops/intel-engine
git add frontend/src/pages/Dashboard.tsx
git commit -m "feat(dashboard): ready 分支重排为决策流(hero→body→页脚)"
```

---

## Task 7: 构建并部署上线 + 线上复核

**Files:** 无(部署)

- [ ] **Step 1: 生产构建**

Run: `cd /Users/prayer/cy/ops/intel-engine/frontend && npm run build`
Expected: PASS,记下新 bundle 名(`dist/assets/index-*.js`)。

- [ ] **Step 2: 同步 OSS**

Run: `cd /Users/prayer/cy/ops/intel-engine/frontend && aliyun oss sync dist/ oss://intel-engine-web/ --endpoint=oss-cn-hangzhou.aliyuncs.com -f`
Expected: `Succeed: Total num: N`

- [ ] **Step 3: 刷新 CDN**

Run: `aliyun cdn RefreshObjectCaches --ObjectPath "https://intel.yisuitec.com/" --ObjectType Directory`
Expected: 返回 `RefreshTaskId`

- [ ] **Step 4: 线上复核**

Run: `curl -s "https://intel.yisuitec.com/index.html?t=$(date +%s)" | grep -oE 'index-[A-Za-z0-9_]+\.js' | head -1`
确认引用的是 Step 1 的新 bundle;再用浏览器开 `https://intel.yisuitec.com/dashboard?email=test@test.com` 复跑 Task 6 Step 5 的 1–7 项。

- [ ] **Step 5: 无新增前端提交(部署不改码);如有 .env 等改动再提交**

---

## Self-Review

**Spec 覆盖:**
- 区块1 身份条(管理入口)→ Task 6(IdentityBand 沿用 manageHref,删独立管理卡)✓
- 区块2 今日决策 hero + 空态兜底 → Task 1 + Task 6 ✓
- 区块3 决策∥日历 响应式 → Task 4(`grid lg:grid-cols-2`)✓
- 区块4 四象限保留 2×2 → Task 4(PaidBody 内)+ Task 5(FreeBody 内)✓
- 区块5 情报流 top8+展开、onGo 就地滚 → Task 4 ✓
- 区块6 页脚 监测 strip + 信源折叠 → Task 2 + Task 3 + Task 6 ✓
- 三修正:hero 只吃 priority(Task 1)/ 空态兜底(Task 1)/ onGo 不上提(Task 4 内置)✓

**占位符扫描:** 无 TBD/TODO;每个改码步骤均含完整代码。✓

**类型一致性:**
- `DecisionHero` props(correlation/intel/newCount/onSelect/onJumpDecisions/onJumpFeed)在 Task 6 调用处一一对应。✓
- `PaidBody`/`FreeBody` 新增 `quad`/`onQuad` 与 Task 6 传入的 `quad`/`setQuad` 对应;`setQuad` 类型 `(q: Quadrant | null) => void` 与 `onQuad`/`onSelect` 兼容(注:`DecisionHero.onSelect` 标 `(q: Quadrant) => void`,`setQuad` 接受 `Quadrant | null`,赋值兼容)。✓
- `MonitorPulse.variant`、`SourcePanel.collapsible` 在 Task 6 使用处与定义一致。✓
- `PriorityHeatmap` 的 `active: Quadrant | null` / `onSelect: (q: Quadrant | null) => void` 与 Task 4/5 传入的 `quad`/`onQuad` 一致。✓
- feed 折叠常量 `FEED_PREVIEW` 仅 PaidBody 内部使用,无跨文件引用漂移。✓

**风险点提示:** Task 4 单独 build 会因 Dashboard 旧调用报错,属预期,Task 6 修复后统一通过——已在 Task 4 Step 2 注明。
