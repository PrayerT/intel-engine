export type SortKey = 'age' | 'cred'
export type FilterKey = 'all' | 'off'

export function ControlBar({
  sort,
  setSort,
  filter,
  setFilter,
  count,
}: {
  sort: SortKey
  setSort: (s: SortKey) => void
  filter: FilterKey
  setFilter: (f: FilterKey) => void
  count: number
}) {
  const segBtn = (k: SortKey, label: string) => (
    <button
      onClick={() => setSort(k)}
      className={`px-[11px] py-[5px] cursor-pointer ${sort === k ? 'bg-brand text-white' : 'bg-surface text-muted'}`}
    >
      {label}
    </button>
  )
  const chip = (k: FilterKey, label: string) => (
    <button
      onClick={() => setFilter(k)}
      className={`rounded-[7px] px-[11px] py-[5px] cursor-pointer border ${
        filter === k ? 'border-brand text-brand font-semibold' : 'border-line text-muted bg-surface'
      }`}
      style={filter === k ? { background: 'rgba(23,107,92,.06)' } : undefined}
    >
      {label}
    </button>
  )
  return (
    <div className="sticky top-[58px] z-10 bg-canvas flex items-center gap-[18px] py-2.5 border-b border-line text-[12.5px] flex-wrap">
      排序
      <span className="inline-flex border border-line rounded-[8px] overflow-hidden">
        {segBtn('age', '时效 ↓')}
        {segBtn('cred', '可信度 ↓')}
      </span>
      过滤
      {chip('all', '全部')}
      {chip('off', '仅官方以上')}
      <span className="ml-auto font-mono text-faint tabular-nums">{count} 条 · 完整摘要</span>
    </div>
  )
}
