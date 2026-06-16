import { CorrelationPanel } from './CorrelationPanel'
import { TimelinePanel } from './TimelinePanel'
import { IntelEntry } from './IntelEntry'
import { LockMask } from './LockMask'
import { UpgradeCTA } from './UpgradeCTA'
import { INTEL } from '../data/demo'
import type { Intel } from '../types'

/** 免费视图主体:维度 chips + 打码样品 + 标题级 feed + 升级 CTA。 */
export function FreeBody({ intel = INTEL }: { intel?: Intel[] }) {
  return (
    <>
      <div className="flex items-center gap-2 flex-wrap mb-5 text-[12px]">
        <span className="rounded-[6px] px-2.5 py-1 bg-brand text-white">全部</span>
        <span className="rounded-[6px] px-2.5 py-1 border border-line text-muted">仅官方以上 ▰▰▰▱</span>
        <span className="rounded-[6px] px-2.5 py-1 border border-line text-muted">关税</span>
        <span className="rounded-[6px] px-2.5 py-1 border border-line text-muted">经济</span>
        <span className="text-faint ml-1">可信度排序与跨源关联,升级后解锁</span>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4 mb-6">
        <LockMask title="升级解锁 · 完整关联分析">
          <CorrelationPanel onGo={() => {}} />
        </LockMask>
        <LockMask title="升级解锁 · 政策时间轴">
          <TimelinePanel />
        </LockMask>
      </div>

      <div className="flex items-center justify-between border-b border-line pb-2 mb-1">
        <span className="text-[13px] font-semibold">情报流 · 标题级预览</span>
        <span className="font-mono text-[12px] text-faint tabular-nums">{intel.length} 条</span>
      </div>
      <div>
        {intel.map((it) => (
          <IntelEntry key={it.id} it={it} free />
        ))}
      </div>
      <p className="text-[12px] text-faint mt-3">以上为标题级预览。完整摘要、可信度排序、关联与时间轴为专业版内容。</p>

      <UpgradeCTA />
    </>
  )
}
