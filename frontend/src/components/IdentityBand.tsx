import { SUB } from '../data/demo'

export function IdentityBand({ tier, topic, email, manageHref }: { tier: 'free' | 'paid'; topic?: string; email?: string; manageHref?: string }) {
  const paid = tier === 'paid'
  const heading = topic || SUB.topic
  const addr = email || SUB.email
  return (
    <section className="pt-7 pb-3">
      <div className="font-mono text-[12px] text-muted flex items-center gap-2 mb-2">
        <span className="text-brand">●</span> 你的情报雷达
        <span className={`text-[11px] font-semibold rounded-[6px] px-2 py-0.5 border ${paid ? 'border-brand text-brand' : 'border-line text-muted'}`}>
          {paid ? '专业版' : '免费版'}
        </span>
      </div>
      <h1 className="font-disp text-[27px] font-semibold tracking-tight text-ink m-0 mb-1.5">{heading}</h1>
      <div className="text-[13px] text-faint">
        已登录 {addr} · <a className="text-muted hover:text-ink" href="/login">切换账号 ↗</a>
        {manageHref && <> · <a className="text-muted hover:text-ink" href={manageHref}>管理需求 ↗</a></>}
      </div>
    </section>
  )
}
