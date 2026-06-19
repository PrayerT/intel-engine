import type { HeartbeatData } from '../lib/api'
import type { SourceItem } from '../data/demo'
import type { Metric } from '../types'
import { useCountUp } from '../lib/useCountUp'

/** ③ 监测脉搏面板 —— 合并旧 Heartbeat + MetricsBar:复爬节奏 + 信源分层点阵 + 获得感数字。 */

const TIERS: { key: SourceItem['tier']; label: string; color: string }[] = [
  { key: 'official', label: '官方', color: 'var(--color-toff)' },
  { key: 'authority', label: '权威', color: 'var(--color-tauth)' },
  { key: 'local', label: '地方', color: 'var(--color-tlocal)' },
  { key: 'self', label: '自媒体', color: 'var(--color-tself)' },
]

function StatNum({ m }: { m: Metric }) {
  const n = useCountUp(m.value)
  return (
    <div>
      <div className={`font-mono text-[21px] font-medium tracking-tight leading-none ${m.accent ? 'text-amber' : 'text-ink'}`}>
        {n}
        <span className="text-[12px] text-faint font-normal">{m.unit === '%' ? '%' : ` ${m.unit}`}</span>
      </div>
      <div className="text-[11.5px] text-muted mt-1 leading-snug">{m.label}</div>
    </div>
  )
}

export function MonitorPulse({
  heartbeat,
  sources = [],
  metrics = [],
  tier,
  onViewSources,
  variant = 'full',
}: {
  heartbeat?: HeartbeatData
  sources?: SourceItem[]
  metrics?: Metric[]
  tier: 'free' | 'paid'
  onViewSources?: () => void
  variant?: 'full' | 'strip'
}) {
  const hasSourceList = sources.length > 0
  // 有信源清单 → 按四阶聚合;否则退化用 heartbeat 的官方/权威两项
  const tierCounts = hasSourceList
    ? TIERS.map((t) => ({ ...t, n: sources.filter((s) => s.tier === t.key).length }))
    : [
        { key: 'official' as const, label: '官方', color: 'var(--color-toff)', n: heartbeat?.official ?? 0 },
        { key: 'authority' as const, label: '权威', color: 'var(--color-tauth)', n: heartbeat?.authoritative ?? 0 },
      ]

  if (variant === 'strip') {
    return (
      <div className="bg-surface border border-line rounded-[12px] px-4 py-3 flex flex-wrap items-center gap-x-5 gap-y-2" style={{ boxShadow: 'var(--elev-1)' }}>
        <span className="flex items-center gap-2 text-[12.5px]">
          <span className="w-[7px] h-[7px] rounded-full bg-brand pulse-dot shrink-0" />
          <b className="text-ink font-semibold">监测中</b>
        </span>
        {heartbeat && (
          <span className="text-[12px] text-muted">
            上次复爬 <span className="font-mono tabular-nums text-ink">{heartbeat.lastCrawl}</span>
            {' · '}下次 ~<span className="font-mono tabular-nums text-ink">{heartbeat.next}</span>
          </span>
        )}
        <span className="flex items-center gap-3 text-[12px]">
          {tierCounts.map((t) => (
            <span key={t.key} className="flex items-center gap-1.5 text-muted">
              <span className="w-2 h-2 rounded-full shrink-0" style={{ background: t.color, border: '1px solid rgba(19,33,30,.10)' }} />
              {t.label} <span className="font-mono tabular-nums text-ink">{t.n}</span>
            </span>
          ))}
        </span>
        {hasSourceList && (
          <button onClick={onViewSources} className="ml-auto text-[12px] text-brand font-medium cursor-pointer hover:text-brandh">
            查看全部 {sources.length} 个信源 →
          </button>
        )}
      </div>
    )
  }

  return (
    <div className="bg-surface border border-line rounded-[14px] p-[18px] h-full flex flex-col" style={{ boxShadow: 'var(--elev-1)' }}>
      {/* 头部:监测中 + 复爬节奏 */}
      <div className="flex items-center gap-2 mb-2">
        <span className="w-[7px] h-[7px] rounded-full bg-brand pulse-dot shrink-0" />
        <b className="text-[13px] text-ink font-semibold">监测中</b>
        <span className="font-mono text-[11px] text-brand ml-auto tracking-wide">live</span>
      </div>
      {heartbeat && (
        <div className="text-[12px] text-muted flex flex-wrap gap-x-3 gap-y-0.5">
          <span>上次复爬 <span className="font-mono tabular-nums text-ink">{heartbeat.lastCrawl}</span></span>
          <span>下次 ~<span className="font-mono tabular-nums text-ink">{heartbeat.next}</span></span>
        </div>
      )}

      {/* 信源分层点阵 */}
      <div className="border-t border-line pt-3 mt-3">
        <div className="font-mono text-[11px] text-faint mb-2 tracking-wide">信源分层</div>
        <div className="grid grid-cols-2 gap-y-1.5 gap-x-4">
          {tierCounts.map((t) => (
            <div key={t.key} className="flex items-center gap-2 text-[12.5px]">
              <span className="w-2 h-2 rounded-full shrink-0" style={{ background: t.color, border: '1px solid rgba(19,33,30,.10)' }} />
              <span className="text-muted">{t.label}</span>
              <span className="font-mono tabular-nums text-ink ml-auto">{t.n}</span>
            </div>
          ))}
        </div>
      </div>

      {/* 获得感数字(仅付费) */}
      {tier === 'paid' && metrics.length > 0 && (
        <div className="border-t border-line pt-3 mt-3 grid grid-cols-2 gap-x-4 gap-y-3.5">
          {metrics.slice(0, 4).map((m, i) => (
            <StatNum key={i} m={m} />
          ))}
        </div>
      )}

      {/* 查看全部信源 */}
      {hasSourceList && (
        <button
          onClick={onViewSources}
          className="mt-auto pt-3 border-t border-line w-full text-left text-[12px] text-brand font-medium cursor-pointer hover:text-brandh"
          style={{ marginTop: 'auto' }}
        >
          查看全部 {sources.length} 个信源 →
        </button>
      )}
    </div>
  )
}
