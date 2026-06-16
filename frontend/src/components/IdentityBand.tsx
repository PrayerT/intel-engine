import { SUB } from '../data/demo'

export function IdentityBand({ tier }: { tier: 'free' | 'paid' }) {
  const paid = tier === 'paid'
  return (
    <section className="pt-[30px] pb-2">
      <div className="font-mono text-[12px] text-muted flex items-center gap-2 mb-2">
        <span className="text-brand">●</span> 你的情报雷达
        <span className={`text-[11px] font-semibold rounded-[6px] px-2 py-0.5 border ${paid ? 'border-brand text-brand' : 'border-line text-muted'}`}>
          {paid ? '专业版' : '免费版'}
        </span>
      </div>
      <h1 className="font-disp text-[30px] font-semibold tracking-tight text-ink m-0 mb-1.5">{SUB.topic}</h1>
      <div className="text-[13px] text-faint">
        已登录 {SUB.email} · <a className="text-muted hover:text-ink" href="#">切换账号 ↗</a>
      </div>
    </section>
  )
}
