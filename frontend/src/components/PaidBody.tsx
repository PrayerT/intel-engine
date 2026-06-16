import { useMemo, useState } from 'react'
import { CorrelationPanel } from './CorrelationPanel'
import { TimelinePanel } from './TimelinePanel'
import { ControlBar } from './ControlBar'
import type { SortKey, FilterKey } from './ControlBar'
import { IntelEntry } from './IntelEntry'
import { INTEL } from '../data/demo'

/** 付费视图主体:关联 ∥ 时间轴 + 控制条 + 完整摘要 feed。 */
export function PaidBody() {
  const [sort, setSort] = useState<SortKey>('age')
  const [filter, setFilter] = useState<FilterKey>('all')
  const [hl, setHl] = useState<string | null>(null)

  const list = useMemo(() => {
    const arr = INTEL.filter((it) => filter === 'all' || it.tier >= 3)
    return [...arr].sort((a, b) => (sort === 'age' ? a.ageDays - b.ageDays : b.tier - a.tier))
  }, [sort, filter])

  const onGo = (id: string) => {
    setFilter('all')
    setHl(id)
    setTimeout(() => document.getElementById(id)?.scrollIntoView({ behavior: 'smooth', block: 'center' }), 0)
    setTimeout(() => setHl(null), 1600)
  }

  return (
    <>
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4 mb-6">
        <CorrelationPanel onGo={onGo} />
        <TimelinePanel />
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
