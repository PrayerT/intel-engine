import { useNavigate } from 'react-router-dom'
import { PRICE } from '../data/site'

export function UpgradeCTA() {
  const nav = useNavigate()
  return (
    <div className="border border-line rounded-[12px] p-5 mt-6" style={{ background: 'rgba(23,107,92,.05)' }}>
      <h2 className="font-disp text-[18px] font-semibold mb-1 text-ink">升级专业版,看懂每条情报的影响与脉络</h2>
      <p className="text-[13px] text-muted mb-3.5">完整中文摘要 · 跨条关联分析 · 政策时间轴 · 按可信度排序</p>
      <div className="flex items-center gap-4 flex-wrap">
        <button
          onClick={() => nav('/upgrade?from=dashboard')}
          className="bg-brand text-white font-semibold rounded-[10px] px-5 py-2.5 cursor-pointer active:translate-y-px"
        >
          升级专业版 · <span className="font-mono tabular-nums">¥{PRICE.monthly}</span>/月
        </button>
        <a href="/#pricing" className="text-[13px] text-brand hover:underline">查看免费 vs 专业版对比 →</a>
      </div>
      <p className="text-[11px] text-faint mt-3">演示 · 模拟收款</p>
    </div>
  )
}
