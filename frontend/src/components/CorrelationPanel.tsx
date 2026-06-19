import { CONCLUSION, DECISIONS } from '../data/demo'
import type { Decision, Priority } from '../types'

const PRIO: Record<Priority, { bg: string; fg: string }> = {
  '高': { bg: 'rgba(192,57,43,.10)', fg: '#C0392B' },
  '中高': { bg: 'rgba(201,86,10,.10)', fg: '#C0560A' },
  '中': { bg: 'rgba(156,107,22,.12)', fg: '#9C6B16' },
  '低': { bg: 'rgba(19,33,30,.06)', fg: '#7A857F' },
}
const ORDER: Record<Priority, number> = { '高': 0, '中高': 1, '中': 2, '低': 3 }

function PrioBadge({ p }: { p: Priority }) {
  const s = PRIO[p] || PRIO['中']
  return (
    <span className="font-mono text-[11px] px-2 py-0.5 rounded-full shrink-0" style={{ background: s.bg, color: s.fg }}>
      {p}
    </span>
  )
}

/** 当前决策分析 —— 把本批情报转成「今天先动什么」的决策项;依据可点定位 feed。 */
export function CorrelationPanel({ onGo, conclusion = CONCLUSION, decisions = DECISIONS }: {
  onGo: (id: string) => void; conclusion?: string; decisions?: Decision[]
}) {
  const ordered = [...decisions].sort((a, b) => (ORDER[a.priority] ?? 9) - (ORDER[b.priority] ?? 9))
  return (
    <div className="bg-surface border border-line rounded-[12px] p-[18px]" style={{ boxShadow: '0 1px 2px rgba(19,33,30,.04)' }}>
      <h4 className="font-disp text-[13px] font-semibold mb-2.5 flex items-center gap-2">
        <span className="text-brand">◆</span> 现在该做什么 · 当前风险与动作
      </h4>
      {conclusion && <div className="text-[12.5px] text-muted bg-canvas rounded-[8px] px-3 py-2.5 mb-3">{conclusion}</div>}
      {ordered.map((d, i) => (
        <div key={i} className="py-2.5 border-t border-line first:border-t-0">
          <div className="flex items-center gap-2 mb-1">
            <PrioBadge p={d.priority} />
            <span className="font-semibold text-[13px]">{d.theme}</span>
          </div>
          <div className="text-[12.5px] text-muted mb-1">{d.judgment}</div>
          {d.impact && <div className="text-[11.5px] text-faint mb-1.5">影响:{d.impact}</div>}
          {d.action && (
            <div className="text-[12.5px] text-ink mb-1.5 rounded-[8px] px-2.5 py-1.5" style={{ background: 'rgba(23,107,92,.06)' }}>
              <span className="text-brand font-semibold">建议动作 · </span>{d.action}
            </div>
          )}
          {d.links.length > 0 && (
            <div className="text-[11.5px] text-faint">
              依据:
              {d.links.map((l, j) => (
                <span key={j}>
                  {j > 0 && ' · '}
                  <button onClick={() => onGo(l.to)} className="text-brand hover:underline cursor-pointer">
                    {l.label}
                  </button>
                </span>
              ))}
            </div>
          )}
        </div>
      ))}
    </div>
  )
}
