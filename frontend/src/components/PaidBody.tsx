import { useMemo, useState } from 'react'
import { CorrelationPanel } from './CorrelationPanel'
import { TimelinePanel } from './TimelinePanel'
import { ControlBar } from './ControlBar'
import type { SortKey, FilterKey } from './ControlBar'
import { IntelEntry } from './IntelEntry'
import { INTEL } from '../data/demo'
import type { Intel, Thread, Milestone } from '../types'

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

/** 付费视图主体:关联 ∥ 时间轴 + 控制条 + 完整摘要 feed。 */
export function PaidBody({
  intel = INTEL,
  correlation,
  timeline,
}: {
  intel?: Intel[]
  correlation?: { overview: string; threads: Thread[] } | null
  timeline?: { milestones: Milestone[]; trajectory: string } | null
}) {
  const [sort, setSort] = useState<SortKey>('age')
  const [filter, setFilter] = useState<FilterKey>('all')
  const [hl, setHl] = useState<string | null>(null)

  const list = useMemo(() => {
    const arr = intel.filter((it) => filter === 'all' || it.tier >= 3)
    return [...arr].sort((a, b) => (sort === 'age' ? a.ageDays - b.ageDays : b.tier - a.tier))
  }, [sort, filter, intel])

  const onGo = (id: string) => {
    setFilter('all')
    setHl(id)
    setTimeout(() => document.getElementById(id)?.scrollIntoView({ behavior: 'smooth', block: 'center' }), 0)
    setTimeout(() => setHl(null), 1600)
  }

  return (
    <>
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4 mb-6">
        {correlation ? (
          <CorrelationPanel onGo={onGo} overview={correlation.overview} threads={correlation.threads} />
        ) : (
          <Pending title="情报脉络 · 关联分析" note="AI 正在生成跨源关联分析,约 1–2 分钟…本页稍后自动更新。" />
        )}
        {timeline ? (
          <TimelinePanel milestones={timeline.milestones} trajectory={timeline.trajectory} />
        ) : (
          <Pending title="政策时间轴" note="AI 正在梳理政策时间轴,约 1–2 分钟…本页稍后自动更新。" />
        )}
      </div>
      <ControlBar sort={sort} setSort={setSort} filter={filter} setFilter={setFilter} count={list.length} />
      <div>
        {list.map((it) => (
          <IntelEntry key={it.id} it={it} highlighted={hl === it.id} />
        ))}
      </div>
    </>
  )
}
