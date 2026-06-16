import { ArrowUpRight, Lock } from '@phosphor-icons/react'
import type { Intel } from '../types'
import { TrustMeter } from './TrustMeter'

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
        <a href="#" className="text-ink hover:text-brand">{it.title}</a>
      </h3>
      <div className="text-[12.5px] text-brand font-medium mb-1.5">关键事实:{it.fact}</div>
      {!free && <p className="text-[13px] text-muted max-w-[64ch]">{it.summary}</p>}
      <div className="flex justify-between items-center mt-2 font-mono text-[11.5px] text-faint">
        {free ? (
          <span className="text-brand inline-flex items-center gap-1">
            <Lock size={12} weight="fill" /> 订阅解锁完整分析
          </span>
        ) : (
          <span className="text-brand">完整分析已解锁</span>
        )}
        <span className="inline-flex items-center gap-1">
          {it.source} <ArrowUpRight size={13} weight="bold" />
        </span>
      </div>
    </div>
  )
}
