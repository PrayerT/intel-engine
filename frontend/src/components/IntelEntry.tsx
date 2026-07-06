import type { CSSProperties } from 'react'
import { ArrowUpRight, Lock } from '@phosphor-icons/react'
import type { Intel, Quadrant } from '../types'
import { TrustMeter } from './TrustMeter'

/** 象限色点:重要紧急=实心 / 重要不紧急=描边 / 其余=faint。 */
function quadDotStyle(q?: Quadrant | ''): CSSProperties {
  if (q === '重要紧急') return { background: 'var(--color-brand)' }
  if (q === '重要不紧急') return { background: 'transparent', boxShadow: 'inset 0 0 0 1.5px var(--color-brand)' }
  return { background: 'var(--color-faint)' }
}

/** 情报条目 row。free=true → 标题级(隐藏完整摘要,显示解锁)。 */
export function IntelEntry({
  it,
  highlighted = false,
  free = false,
}: {
  it: Intel
  highlighted?: boolean
  free?: boolean
}) {
  return (
    <div
      id={it.id}
      className={`py-4 border-b border-line transition-colors duration-300 ${highlighted ? 'bg-[rgba(23,107,92,.08)]' : ''}`}
    >
      <div className="flex items-center gap-3 mb-[7px]">
        {it.quadrant && (
          <span className="w-[7px] h-[7px] rounded-full shrink-0" title={it.quadrant} style={quadDotStyle(it.quadrant)} />
        )}
        <span className="text-[11px] text-muted bg-canvas border border-line rounded-[6px] px-[7px] py-0.5">{it.cat}</span>
        <TrustMeter tier={it.tier} />
        {it.isNew && (
          <span className="text-[10px] font-semibold text-amber border rounded-[5px] px-[5px] py-px" style={{ borderColor: 'rgba(180,121,31,.4)' }}>
            新
          </span>
        )}
        <span className="font-mono text-[11px] text-faint ml-auto tabular-nums">{it.ageLabel}</span>
      </div>
      <h3 className="text-[15.5px] font-semibold tracking-tight leading-snug mb-1.5">
        {it.url ? (
          <a href={it.url} target="_blank" rel="noopener noreferrer" className="text-ink hover:text-brand">{it.title}</a>
        ) : (
          <span className="text-ink">{it.title}</span>
        )}
      </h3>
      {it.fact && <div className="text-[12.5px] text-brand font-medium mb-1.5">关键事实:{it.fact}</div>}
      {!free && <p className="text-[13px] text-muted max-w-[64ch]">{it.summary}</p>}
      <div className="flex justify-between items-center mt-2 font-mono text-[11.5px] text-faint">
        {free ? (
          <span className="text-brand inline-flex items-center gap-1">
            <Lock size={12} weight="fill" /> 订阅解锁完整分析
          </span>
        ) : (
          <span className="text-brand">完整分析已解锁</span>
        )}
        {it.url ? (
          <a href={it.url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 hover:text-brand">
            {it.source} <ArrowUpRight size={13} weight="bold" />
          </a>
        ) : (
          <span className="inline-flex items-center gap-1">
            {it.source} <ArrowUpRight size={13} weight="bold" />
          </span>
        )}
      </div>
    </div>
  )
}
