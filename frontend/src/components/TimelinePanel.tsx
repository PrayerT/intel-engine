import { TL_EFFECTIVE, TL_UPCOMING, TL_TRENDS, TRAJECTORY } from '../data/demo'
import type { TimelineNode, TimelineTrend } from '../types'

const DOT = { effective: '#176B5C', upcoming: '#C0560A', trend: '#7A857F' }

function LayerLabel({ children }: { children: string }) {
  return <div className="font-mono text-[11px] text-faint mt-3 mb-0.5 first:mt-1">{children}</div>
}

function NodeRow({ n, dot, onGo, emptyLabel = '—' }: { n: TimelineNode; dot: string; onGo: (id: string) => void; emptyLabel?: string }) {
  return (
    <div className="flex gap-3 py-2 border-t border-line">
      <span className="font-mono text-[11.5px] text-muted whitespace-nowrap pt-0.5 min-w-[78px]">
        {n.date || (n.pending ? '时点待确认' : emptyLabel)}
      </span>
      <span className="w-[9px] h-[9px] rounded-full mt-1 shrink-0 border-2 border-surface" style={{ background: dot }} />
      <div>
        <div className="text-[12.5px] font-semibold">{n.title}</div>
        <div className="text-[11.5px] text-muted">{n.significance}</div>
        {n.links.length > 0 && (
          <div className="text-[11.5px] text-faint mt-0.5">
            依据:
            {n.links.map((l, j) => (
              <span key={j}>
                {j > 0 && ' · '}
                <button onClick={() => onGo(l.to)} className="text-brand hover:underline cursor-pointer">{l.label}</button>
              </span>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}

/** 未来决策时间轴 —— 三层:已生效(当前合规底线) / 即将生效(提前准备) / 趋势研判(战略判断)。 */
export function TimelinePanel({
  onGo,
  trajectory = TRAJECTORY,
  effective = TL_EFFECTIVE,
  upcoming = TL_UPCOMING,
  trends = TL_TRENDS,
}: {
  onGo: (id: string) => void
  trajectory?: string
  effective?: TimelineNode[]
  upcoming?: TimelineNode[]
  trends?: TimelineTrend[]
}) {
  return (
    <div className="bg-surface border border-line rounded-[12px] p-[18px]" style={{ boxShadow: '0 1px 2px rgba(19,33,30,.04)' }}>
      <h4 className="font-disp text-[13px] font-semibold mb-2.5 flex items-center gap-2">
        <span className="text-brand">◆</span> 未来要准备什么 · 政策日历
      </h4>

      {effective.length > 0 && (
        <>
          <LayerLabel>① 已生效 · 当前必须遵守</LayerLabel>
          {effective.map((n, i) => <NodeRow key={i} n={n} dot={DOT.effective} onGo={onGo} emptyLabel="现行" />)}
        </>
      )}
      {upcoming.length > 0 && (
        <>
          <LayerLabel>② 即将生效 · 需提前准备</LayerLabel>
          {upcoming.map((n, i) => <NodeRow key={i} n={n} dot={DOT.upcoming} onGo={onGo} />)}
        </>
      )}
      {trends.length > 0 && (
        <>
          <LayerLabel>③ 趋势研判 · 战略判断</LayerLabel>
          {trends.map((t, i) => (
            <div key={i} className="flex gap-3 py-2 border-t border-line">
              <span className="w-[9px] h-[9px] rounded-full mt-1 shrink-0 border-2 border-surface ml-[82px]" style={{ background: DOT.trend }} />
              <div>
                <div className="text-[12.5px] font-semibold">{t.title}</div>
                <div className="text-[11.5px] text-muted">{t.significance}</div>
              </div>
            </div>
          ))}
        </>
      )}

      {trajectory && (
        <div className="mt-3 text-[12px] text-ink rounded-r-[8px] px-3 py-2.5" style={{ background: 'rgba(23,107,92,.06)', borderLeft: '2px solid #176B5C' }}>
          <b>走势研判:</b>{trajectory}
        </div>
      )}
    </div>
  )
}
