import { Rss } from '@phosphor-icons/react'
import type { SourceItem } from '../data/demo'

const TIER_META: Record<SourceItem['tier'], { label: string; color: string }> = {
  official: { label: '官方', color: '#0E3D35' },
  authority: { label: '权威', color: '#3E726A' },
  local: { label: '地方', color: '#94A3B8' },
  self: { label: '自媒体', color: '#CBD8D4' },
}

/** 监测信源面板:展示 AI 发现的信源 + 可信度分层 + RSS(实时)标记。collapsible=折叠到 <details>(页脚用)。 */
export function SourcePanel({ sources, title = '监测信源', collapsible = false }: { sources: SourceItem[]; title?: string; collapsible?: boolean }) {
  if (!sources.length) return null
  const list = (
    <div className="divide-y divide-line">
      {sources.map((s) => {
        const m = TIER_META[s.tier]
        return (
          <div key={s.domain} className="py-2.5 flex items-center gap-2.5">
            <span className="w-1.5 h-1.5 rounded-full shrink-0" style={{ background: m.color }} />
            <div className="min-w-0 flex-1">
              <div className="text-[13px] text-ink truncate leading-tight">{s.name}</div>
              <div className="font-mono text-[10.5px] text-faint truncate">{s.domain}</div>
            </div>
            {s.rss && (
              <span className="inline-flex items-center gap-1 text-brand shrink-0" title="有 RSS · 实时监测">
                <Rss size={11} weight="bold" />
              </span>
            )}
            <span className="text-[10.5px] font-mono shrink-0 w-9 text-right" style={{ color: m.color }}>
              {m.label}
            </span>
          </div>
        )
      })}
    </div>
  )

  if (collapsible) {
    return (
      <details className="bg-surface border border-line rounded-[14px] p-4">
        <summary className="flex items-center justify-between cursor-pointer list-none">
          <span className="font-mono text-[11px] text-faint tracking-wide">{title}</span>
          <span className="font-mono text-[11px] text-faint tabular-nums">{sources.length} ▾</span>
        </summary>
        <div className="mt-3">{list}</div>
      </details>
    )
  }

  return (
    <div className="bg-surface border border-line rounded-[14px] p-4">
      <div className="flex items-center justify-between mb-3">
        <span className="font-mono text-[11px] text-faint tracking-wide">{title}</span>
        <span className="font-mono text-[11px] text-faint tabular-nums">{sources.length}</span>
      </div>
      {list}
    </div>
  )
}
