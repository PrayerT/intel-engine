import { useMemo } from 'react'
import { CorrelationPanel } from './CorrelationPanel'
import { TimelinePanel } from './TimelinePanel'
import { PriorityHeatmap } from './PriorityHeatmap'
import { IntelEntry } from './IntelEntry'
import { LockMask } from './LockMask'
import { UpgradeCTA } from './UpgradeCTA'
import { INTEL } from '../data/demo'
import type { Intel, Quadrant } from '../types'

/** 免费视图主体:锁区样品 + 四象限分诊 + 标题级 feed(按 quad 过滤) + 升级 CTA。 */
export function FreeBody({
  intel = INTEL,
  quad = null,
  onQuad,
}: {
  intel?: Intel[]
  quad?: Quadrant | null
  onQuad?: (q: Quadrant | null) => void
}) {
  const shown = useMemo(() => (quad ? intel.filter((it) => it.quadrant === quad) : intel), [intel, quad])
  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <LockMask title="升级解锁 · 当前风险与动作">
          <CorrelationPanel onGo={() => {}} />
        </LockMask>
        <LockMask title="升级解锁 · 政策日历">
          <TimelinePanel onGo={() => {}} />
        </LockMask>
      </div>

      {onQuad && <PriorityHeatmap intel={intel} active={quad} onSelect={onQuad} />}

      <div id="feed" style={{ scrollMarginTop: '70px' }}>
        <div className="flex items-center justify-between border-b border-line pb-2 mb-1">
          <span className="text-[13px] font-semibold">情报流 · 标题级预览</span>
          <span className="font-mono text-[12px] text-faint tabular-nums">{shown.length} 条</span>
        </div>
        <div>
          {shown.map((it) => (
            <IntelEntry key={it.id} it={it} free />
          ))}
        </div>
        <p className="text-[12px] text-faint mt-3">以上为标题级预览。完整摘要、可信度排序、关联与时间轴为专业版内容。</p>
      </div>

      <UpgradeCTA />
    </div>
  )
}
