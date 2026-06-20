import type { Metric } from '../types'
import { useCountUp } from '../lib/useCountUp'

function Cell({ m }: { m: Metric }) {
  const n = useCountUp(m.value)
  return (
    <div className="bg-surface px-[18px] py-4">
      <div className={`font-mono text-[26px] font-medium tracking-tight ${m.accent ? 'text-amber' : 'text-ink'}`}>
        {n}
        <span className="text-[13px] text-faint font-normal">{m.unit === '%' ? '%' : ` ${m.unit}`}</span>
      </div>
      <div className="text-[12px] text-muted mt-0.5">{m.label}</div>
    </div>
  )
}

/** 获得感数字条 —— 持续兑现付费价值。 */
export function MetricsBar({ metrics }: { metrics?: Metric[] }) {
  if (!metrics || metrics.length === 0) {
    return <div className="text-[13px] text-muted py-6 text-center">持续监测中，暂无新增</div>
  }
  return (
    <div className="grid grid-cols-2 md:grid-cols-4 gap-px bg-line border border-line rounded-[12px] overflow-hidden my-[18px]">
      {metrics.map((m, i) => (
        <Cell key={i} m={m} />
      ))}
    </div>
  )
}
