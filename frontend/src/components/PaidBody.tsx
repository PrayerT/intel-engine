import { useEffect, useMemo, useState } from 'react'
import { CorrelationPanel } from './CorrelationPanel'
import { TimelinePanel } from './TimelinePanel'
import { PriorityHeatmap } from './PriorityHeatmap'
import { ControlBar } from './ControlBar'
import type { SortKey, FilterKey } from './ControlBar'
import { IntelEntry } from './IntelEntry'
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
  intel,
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

  const intelList = intel || []
  const shown = useMemo(() => (quad ? intelList.filter((it) => it.quadrant === quad) : intelList), [intelList, quad])
  const list = useMemo(() => {
    const arr = shown.filter((it) => filter === 'all' || it.tier >= 3)
    return [...arr].sort((a, b) => (sort === 'age' ? a.ageDays - b.ageDays : b.tier - a.tier))
  }, [sort, filter, shown])
  const visible = expanded ? list : list.slice(0, FEED_PREVIEW)

  useEffect(() => {
    if (!hl) return
    const el = document.getElementById(hl)
    if (el) el.scrollIntoView({ behavior: 'smooth', block: 'center' })
    const t = setTimeout(() => setHl(null), 1600)
    return () => clearTimeout(t)
  }, [hl])

  const onGo = (id: string) => {
    setFilter('all')
    setExpanded(true)
    setHl(id)
  }

  return (
    <div className="space-y-6">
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

      {onQuad && <PriorityHeatmap intel={intelList} active={quad} onSelect={onQuad} />}

      {quad && (
        <div className="flex items-center gap-2 text-[12.5px]">
          <span className="text-muted">筛选:</span>
          <span className="inline-flex items-center gap-2 rounded-full px-3 py-1 font-medium" style={{ background: 'rgba(23,107,92,.08)', color: 'var(--color-brand)' }}>
            {quad} · {shown.length} 条
            <button onClick={() => onQuad?.(null)} className="cursor-pointer hover:opacity-70" aria-label="清除筛选">✕</button>
          </span>
        </div>
      )}

      <div id="feed" style={{ scrollMarginTop: '70px' }}>
        <ControlBar sort={sort} setSort={setSort} filter={filter} setFilter={setFilter} count={list.length} />
        {list.length === 0 ? (
          <div className="text-[13px] text-muted py-6 text-center">持续监测中，暂无新增</div>
        ) : (
          <div>
            {visible.map((it) => (
              <IntelEntry key={it.id} it={it} highlighted={hl === it.id} />
            ))}
          </div>
        )}
        {list.length > FEED_PREVIEW && (
          <button onClick={() => setExpanded((v) => !v)} className="mt-2 w-full text-center text-[12.5px] text-brand font-medium cursor-pointer py-2 border border-line rounded-[10px] hover:border-brand">
            {expanded ? '收起' : `展开全部 ${list.length} 条 ▾`}
          </button>
        )}
      </div>
    </div>
  )
}
