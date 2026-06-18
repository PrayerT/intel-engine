import type { ReactNode } from 'react'
import type { Intel, Quadrant } from '../types'

/** 艾森豪威尔 2×2 优先级热力图:热力=绿色密度(条数越多越深),点击象限筛选下方情报流。
 * 唯一强调色 Viridian(#176B5C → rgba(23,107,92))做密度着色,沿用 Dashboard 既有内联用法。 */

const QUADS: { code: Quadrant; label: string; hint: string }[] = [
  { code: '重要紧急', label: '重要 · 紧急', hint: '立即处理' },
  { code: '重要不紧急', label: '重要 · 不紧急', hint: '规划布局' },
  { code: '不重要紧急', label: '不重要 · 紧急', hint: '快速过滤' },
  { code: '不重要不紧急', label: '不重要 · 不紧急', hint: '低优先' },
]

function HeadCell({ children }: { children: ReactNode }) {
  return <div className="text-center font-mono text-[10.5px] text-faint pb-0.5">{children}</div>
}
function RowHead({ children }: { children: ReactNode }) {
  return <div className="flex items-center justify-center font-mono text-[10.5px] text-faint pr-1">{children}</div>
}

export function PriorityHeatmap({
  intel,
  active,
  onSelect,
}: {
  intel: Intel[]
  active: Quadrant | null
  onSelect: (q: Quadrant | null) => void
}) {
  const counts: Record<Quadrant, number> = { 重要紧急: 0, 重要不紧急: 0, 不重要紧急: 0, 不重要不紧急: 0 }
  let unclassified = 0
  for (const it of intel) {
    if (it.quadrant && it.quadrant in counts) counts[it.quadrant as Quadrant]++
    else unclassified++
  }
  const total = counts.重要紧急 + counts.重要不紧急 + counts.不重要紧急 + counts.不重要不紧急
  const max = Math.max(1, counts.重要紧急, counts.重要不紧急, counts.不重要紧急, counts.不重要不紧急)
  const alpha = (c: number) => (c === 0 ? 0.04 : 0.08 + 0.4 * (c / max))

  const cell = (q: { code: Quadrant; label: string; hint: string }) => {
    const c = counts[q.code]
    const isActive = active === q.code
    const clickable = c > 0
    return (
      <button
        key={q.code}
        type="button"
        disabled={!clickable}
        onClick={() => onSelect(isActive ? null : q.code)}
        aria-pressed={isActive}
        className={`text-left rounded-[10px] p-3 transition-transform ${clickable ? 'cursor-pointer hover:-translate-y-px active:translate-y-px' : 'cursor-default'}`}
        style={{
          backgroundColor: `rgba(23,107,92,${alpha(c)})`,
          outline: isActive ? '2px solid var(--color-brand)' : '1px solid var(--color-line)',
          outlineOffset: '-1px',
          minHeight: '84px',
          opacity: clickable ? 1 : 0.55,
        }}
      >
        <div className="text-[12px] font-semibold text-ink leading-tight">{q.label}</div>
        <div className="text-[10.5px] text-muted mt-0.5">{q.hint}</div>
        <div className="mt-2 font-mono tabular-nums text-ink">
          <span className="text-[22px] font-semibold leading-none">{c}</span>
          <span className="text-[11px] text-muted ml-1">条</span>
        </div>
      </button>
    )
  }

  return (
    <div className="bg-surface border border-line rounded-[12px] p-[18px] mb-6" style={{ boxShadow: '0 1px 2px rgba(19,33,30,.04)' }}>
      <div className="flex items-center justify-between mb-3">
        <h4 className="font-disp text-[13px] font-semibold flex items-center gap-2">
          <span className="text-brand">◆</span> 情报优先级 · 重要 × 紧急
        </h4>
        {active ? (
          <button onClick={() => onSelect(null)} className="text-[11.5px] text-brand font-medium cursor-pointer">清除筛选 ✕</button>
        ) : (
          <span className="text-[11px] text-faint">点击象限筛选下方情报</span>
        )}
      </div>

      {total > 0 ? (
        <div className="grid gap-1.5" style={{ gridTemplateColumns: 'minmax(36px,auto) 1fr 1fr' }}>
          <div />
          <HeadCell>紧急</HeadCell>
          <HeadCell>不紧急</HeadCell>
          <RowHead>重要</RowHead>
          {cell(QUADS[0])}
          {cell(QUADS[1])}
          <RowHead>不重要</RowHead>
          {cell(QUADS[2])}
          {cell(QUADS[3])}
        </div>
      ) : (
        <div className="text-[12.5px] text-muted bg-canvas rounded-[8px] px-3 py-2.5">
          优先级分析将在下次抓取后生效 —— AI 会按「对你生意的重要性 × 时间紧迫性」把每条情报归入四象限。
        </div>
      )}

      {total > 0 && unclassified > 0 && (
        <p className="text-[11px] text-faint mt-2.5">另有 {unclassified} 条待 AI 重新分析(下次抓取后归入象限)</p>
      )}
    </div>
  )
}
