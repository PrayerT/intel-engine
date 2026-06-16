import { OVERVIEW, THREADS } from '../data/demo'
import type { Thread } from '../types'
import { TrustMeter } from './TrustMeter'

/** 关联分析面板 —— 把孤立情报连成脉络;关联标题点击定位 feed。 */
export function CorrelationPanel({ onGo, overview = OVERVIEW, threads = THREADS }: { onGo: (id: string) => void; overview?: string; threads?: Thread[] }) {
  return (
    <div className="bg-surface border border-line rounded-[12px] p-[18px]" style={{ boxShadow: '0 1px 2px rgba(19,33,30,.04)' }}>
      <h4 className="font-disp text-[13px] font-semibold mb-2.5 flex items-center gap-2">
        <span className="text-brand">◆</span> 情报脉络 · 关联分析
      </h4>
      <div className="text-[12.5px] text-muted bg-canvas rounded-[8px] px-3 py-2.5 mb-3">{overview}</div>
      {threads.map((t, i) => (
        <div key={i} className="py-2.5 border-t border-line first:border-t-0">
          <div className="flex justify-between items-center gap-2">
            <span className="font-semibold text-[13px]">{t.theme}</span>
            <TrustMeter tier={t.tier} />
          </div>
          <div className="text-[12.5px] text-muted mt-1 mb-1.5">{t.insight}</div>
          <div className="text-[11.5px] text-faint">
            关联:
            {t.links.map((l, j) => (
              <span key={j}>
                {j > 0 && ' · '}
                <button onClick={() => onGo(l.to)} className="text-brand hover:underline cursor-pointer">
                  {l.label}
                </button>
              </span>
            ))}
          </div>
        </div>
      ))}
    </div>
  )
}
