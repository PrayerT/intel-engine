import { ArrowRight } from '@phosphor-icons/react'
import type { Intel, Quadrant } from '../types'
import { TrustMeter } from './TrustMeter'

/** ② HERO「今日要点」简报带 —— 全页唯一深色块。
 * 取「重要紧急」象限做主角(= 需立即处理);无则降级到「重要不紧急」,再无则提示待分析。
 * 大 N 只列 top3 + "共 N 条",点击任意处 = 按象限筛选 feed 并锚到列表。 */
export function TodayBriefing({
  intel,
  newCount = 0,
  onSelect,
  onJump,
}: {
  intel: Intel[]
  newCount?: number
  onSelect: (q: Quadrant) => void
  onJump?: () => void
}) {
  const byAge = (a: Intel, b: Intel) => a.ageDays - b.ageDays
  const urgent = intel.filter((it) => it.quadrant === '重要紧急').sort(byAge)
  const plan = intel.filter((it) => it.quadrant === '重要不紧急').sort(byAge)

  let mode: 'urgent' | 'plan' | 'none' = 'none'
  let list: Intel[] = []
  let targetQuad: Quadrant = '重要紧急'
  if (urgent.length) { mode = 'urgent'; list = urgent; targetQuad = '重要紧急' }
  else if (plan.length) { mode = 'plan'; list = plan; targetQuad = '重要不紧急' }

  const top = list.slice(0, 3)
  const go = () => { onSelect(targetQuad); onJump?.() }

  return (
    <section
      className="relative overflow-hidden rounded-[14px] px-6 py-6 rise"
      style={{
        background: 'var(--color-night)',
        backgroundImage: 'var(--hero-toplight)',
        border: '1px solid var(--border-brand)',
        boxShadow: 'var(--elev-3)',
      }}
    >
      {/* 顶部受光高光 */}
      <span className="absolute inset-x-0 top-0 h-px" style={{ background: 'rgba(255,255,255,.07)' }} />
      {/* 左侧 Viridian 竖条 */}
      <span
        className="absolute left-0 top-5 bottom-5 w-[3px] rounded-full"
        style={{ background: 'linear-gradient(180deg, transparent, var(--color-brandd) 22%, var(--color-brandd) 78%, transparent)' }}
      />

      <div className="relative pl-3">
        <div className="flex items-start justify-between gap-4 mb-3.5">
          <div className="min-w-0">
            <div className="font-mono text-[12px] flex items-center gap-2" style={{ color: 'var(--color-brandd)' }}>
              <span>◆</span> 今日要点
            </div>
            <h2 className="font-disp text-[20px] font-semibold tracking-tight mt-1.5" style={{ color: 'var(--text-primary)' }}>
              {mode === 'urgent' && (<>共 <span style={{ color: 'var(--color-brandd)' }}>{urgent.length}</span> 条需立即处理</>)}
              {mode === 'plan' && (<>暂无需立即处理 · {plan.length} 条重要待规划</>)}
              {mode === 'none' && <>优先级分析将在下次抓取后生效</>}
            </h2>
          </div>
          <div className="flex flex-col items-end gap-1.5 shrink-0">
            {newCount > 0 && (
              <span className="text-[12px] font-medium whitespace-nowrap" style={{ color: 'var(--color-amber)' }}>
                自上次新增 {newCount} 条
              </span>
            )}
            {mode !== 'none' && (
              <button
                onClick={go}
                className="inline-flex items-center gap-1 text-[12.5px] font-medium cursor-pointer hover:opacity-80"
                style={{ color: 'var(--color-brandd)' }}
              >
                查看全部 <ArrowRight size={13} weight="bold" />
              </button>
            )}
          </div>
        </div>

        {mode === 'none' ? (
          <p className="text-[13px] max-w-[60ch] leading-relaxed" style={{ color: 'var(--text-secondary)' }}>
            AI 会按「对你生意的重要性 × 时间紧迫性」把每条情报归入四象限,下次抓取后这里会列出需要你立即处理的情报。
          </p>
        ) : (
          <div>
            {top.map((it, i) => (
              <button
                key={it.id}
                onClick={go}
                className="group w-full text-left flex items-center gap-3 py-2.5 cursor-pointer rise"
                style={{
                  borderTop: i === 0 ? 'none' : '1px solid rgba(255,255,255,.07)',
                  animationDelay: `${i * 80}ms`,
                }}
              >
                <span
                  className="font-mono text-[11px] px-2 py-0.5 rounded-[6px] shrink-0"
                  style={{ color: 'var(--text-secondary)', border: '1px solid rgba(255,255,255,.10)' }}
                >
                  {it.cat}
                </span>
                <span
                  className="text-[14.5px] font-medium truncate flex-1 group-hover:underline"
                  style={{ color: 'var(--text-primary)' }}
                >
                  {it.title}
                </span>
                <span className="hidden sm:inline-flex shrink-0">
                  <TrustMeter tier={it.tier} onDark />
                </span>
                <span className="font-mono text-[11px] shrink-0 tabular-nums" style={{ color: 'var(--text-tertiary)' }}>
                  {it.ageLabel}
                </span>
              </button>
            ))}
          </div>
        )}
      </div>
    </section>
  )
}
