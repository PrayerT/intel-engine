import { ArrowRight } from '@phosphor-icons/react'
import type { Decision, Intel, Quadrant } from '../types'
import { TodayBriefing } from './TodayBriefing'

const URGENT = new Set<Decision['priority']>(['高', '中高'])

/** ② 今日决策 hero —— 全页唯一深色块。
 * 就绪(correlation 已生成)= 结论 + 需立即处理计数 + 「查看决策」CTA(锚到 #decisions)。
 * 未就绪(correlation==null,约 1-2 分钟富集窗口)= 退回四象限快照(TodayBriefing)+ 生成中提示,永不空屏。 */
export function DecisionHero({
  correlation,
  intel,
  newCount = 0,
  onSelect,
  onJumpDecisions,
  onJumpFeed,
}: {
  correlation: { conclusion: string; decisions: Decision[] } | null
  intel: Intel[]
  newCount?: number
  onSelect: (q: Quadrant) => void
  onJumpDecisions: () => void
  onJumpFeed?: () => void
}) {
  const decisions = correlation?.decisions ?? []
  const ready = !!correlation && decisions.length > 0

  if (!ready) {
    return (
      <div>
        <TodayBriefing intel={intel} newCount={newCount} onSelect={onSelect} onJump={onJumpFeed} />
        <p className="text-[11.5px] text-muted mt-2 pl-1">
          <span className="text-brand">●</span> AI 正在生成今日决策(摘要 / 关联 / 时间轴),约 1–2 分钟,本页自动更新。
        </p>
      </div>
    )
  }

  const urgentN = decisions.filter((d) => URGENT.has(d.priority)).length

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
      <span className="absolute inset-x-0 top-0 h-px" style={{ background: 'rgba(255,255,255,.07)' }} />
      <span
        className="absolute left-0 top-5 bottom-5 w-[3px] rounded-full"
        style={{ background: 'linear-gradient(180deg, transparent, var(--color-brandd) 22%, var(--color-brandd) 78%, transparent)' }}
      />
      <div className="relative pl-3">
        <div className="flex items-start justify-between gap-4 mb-3">
          <div className="min-w-0">
            <div className="font-mono text-[12px] flex items-center gap-2" style={{ color: 'var(--color-brandd)' }}>
              <span>◆</span> 今日决策
            </div>
            <h2 className="font-disp text-[20px] font-semibold tracking-tight mt-1.5" style={{ color: 'var(--text-primary)' }}>
              {urgentN > 0
                ? (<>共 <span style={{ color: 'var(--color-brandd)' }}>{urgentN}</span> 件需立即处理</>)
                : (<>暂无需立即处理 · {decisions.length} 件待规划</>)}
            </h2>
          </div>
          <div className="flex flex-col items-end gap-1.5 shrink-0">
            {newCount > 0 && (
              <span className="text-[12px] font-medium whitespace-nowrap" style={{ color: 'var(--color-amber)' }}>
                自上次新增 {newCount} 条
              </span>
            )}
            <button
              onClick={onJumpDecisions}
              className="inline-flex items-center gap-1 text-[12.5px] font-medium cursor-pointer hover:opacity-80"
              style={{ color: 'var(--color-brandd)' }}
            >
              查看决策 <ArrowRight size={13} weight="bold" />
            </button>
          </div>
        </div>
        <p className="text-[13.5px] max-w-[68ch] leading-relaxed" style={{ color: 'var(--text-secondary)' }}>
          {correlation!.conclusion}
        </p>
      </div>
    </section>
  )
}
