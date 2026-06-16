import { MILESTONES, TRAJECTORY } from '../data/demo'
import type { Milestone } from '../types'
import { TIER } from '../lib/tier'

/** 政策时间轴面板 —— 节点按可信度着色,官方=深绿实心。 */
export function TimelinePanel({ milestones = MILESTONES, trajectory = TRAJECTORY }: { milestones?: Milestone[]; trajectory?: string }) {
  return (
    <div className="bg-surface border border-line rounded-[12px] p-[18px]" style={{ boxShadow: '0 1px 2px rgba(19,33,30,.04)' }}>
      <h4 className="font-disp text-[13px] font-semibold mb-2.5 flex items-center gap-2">
        <span className="text-brand">◆</span> 政策时间轴
      </h4>
      {milestones.map((m, i) => (
        <div key={i} className="flex gap-3 py-2.5 border-t border-line first:border-t-0">
          <span className="font-mono text-[11.5px] text-muted whitespace-nowrap pt-0.5 min-w-[78px]">{m.date}</span>
          <span
            className="w-[9px] h-[9px] rounded-full mt-1 shrink-0 border-2 border-surface"
            style={{ background: TIER[m.tier].color }}
          />
          <div>
            <div className="text-[12.5px] font-semibold">{m.title}</div>
            <div className="text-[11.5px] text-muted">{m.sig}</div>
          </div>
        </div>
      ))}
      <div
        className="mt-3 text-[12px] text-ink rounded-r-[8px] px-3 py-2.5"
        style={{ background: 'rgba(23,107,92,.06)', borderLeft: '2px solid #176B5C' }}
      >
        <b>走势研判:</b>
        {trajectory}
      </div>
    </div>
  )
}
