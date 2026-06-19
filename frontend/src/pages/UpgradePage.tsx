import { useNavigate } from 'react-router-dom'
import { Check, X, ArrowLeft, ArrowRight } from '@phosphor-icons/react'
import { Header } from '../components/Header'
import { Reveal } from '../components/Reveal'
import { PRICING, PRICE } from '../data/site'
import { upgrade } from '../lib/api'

function Val({ v }: { v: string | boolean }) {
  if (typeof v === 'boolean')
    return v ? <Check size={16} weight="bold" className="text-brand" /> : <X size={15} className="text-faint" />
  return <span className="text-[13px] text-ink text-right">{v}</span>
}

export function UpgradePage() {
  const nav = useNavigate()

  return (
    <div className="min-h-[100dvh] bg-mist text-ink">
      <Header onLight />
      <div className="max-w-[920px] mx-auto px-6">
        <button
          onClick={() => nav('/dashboard?tier=free')}
          className="inline-flex items-center gap-1.5 text-[13px] text-muted hover:text-ink mt-6 cursor-pointer"
        >
          <ArrowLeft size={14} /> 返回 Dashboard
        </button>

        {/* 巨幅标题 */}
        <Reveal>
          <div className="text-center pt-[clamp(40px,8vh,88px)] pb-12">
            <div className="font-mono text-[12px] text-brand mb-4 tracking-wider">升级专业版</div>
            <h1 className="font-disp font-semibold tracking-tight mb-5" style={{ fontSize: 'clamp(32px,5vw,56px)', lineHeight: 1.1, letterSpacing: '-0.02em' }}>
              解锁完整情报,
              <br className="hidden sm:block" />
              而不只是标题
            </h1>
            <p className="text-[16px] text-muted max-w-[56ch] mx-auto leading-relaxed">
              从「知道发生了什么」到「看懂它对你意味着什么」——完整中文摘要、跨条关联分析、政策时间轴,按可信度排序、只看官方以上。
            </p>
          </div>
        </Reveal>

        {/* 两卡对比 */}
        <div className="grid md:grid-cols-2 gap-6 pb-16 items-start">
          {/* 免费版 */}
          <Reveal>
            <div className="rounded-[22px] bg-surface p-8 h-full flex flex-col">
              <div className="font-disp text-[20px] font-semibold mb-1">免费版</div>
              <div className="font-mono text-[34px] font-medium tabular-nums mb-1">¥0</div>
              <div className="text-[12px] text-faint mb-6">标题级预览,先看个轮廓</div>
              <ul className="flex-1">
                {PRICING.map((r) => (
                  <li key={r.cap} className="flex items-center justify-between gap-3 py-3 border-b border-line last:border-0">
                    <span className="text-[13.5px] text-muted">{r.cap}</span>
                    <Val v={r.free} />
                  </li>
                ))}
              </ul>
              <button
                onClick={() => nav('/dashboard?tier=free')}
                className="mt-7 w-full py-3 rounded-full border border-line text-ink font-medium text-[15px] transition-colors hover:border-brand hover:text-brand cursor-pointer"
              >
                继续用免费版
              </button>
            </div>
          </Reveal>

          {/* 专业版(强调) */}
          <Reveal delay={0.1}>
            <div className="relative rounded-[22px] bg-surface p-8 h-full flex flex-col" style={{ boxShadow: 'rgba(23,107,92,.10) 0 16px 50px', outline: '1.5px solid var(--color-brand)' }}>
              <span className="absolute top-6 right-6 font-mono text-[11px] text-brand bg-brand/8 px-2.5 py-1 rounded-full">推荐</span>
              <div className="font-disp text-[20px] font-semibold mb-1">专业版</div>
              <div className="flex items-baseline gap-2 mb-1">
                <span className="font-mono text-[34px] font-medium tabular-nums">¥{PRICE.monthly}</span>
                <span className="text-[14px] text-muted">/月</span>
                <span className="font-mono text-[14px] text-faint line-through tabular-nums">¥{PRICE.anchor}</span>
              </div>
              <div className="text-[12px] text-faint mb-6">限验证期早鸟价 · 可随时取消</div>
              <ul className="flex-1">
                {PRICING.map((r) => (
                  <li key={r.cap} className="flex items-center justify-between gap-3 py-3 border-b border-line last:border-0">
                    <span className="text-[13.5px] text-ink">{r.cap}</span>
                    <Val v={r.pro} />
                  </li>
                ))}
              </ul>

              {/* 假收款 */}
              <div className="mt-7 flex items-center gap-4">
                <div className="w-[88px] h-[88px] shrink-0 rounded-[12px] bg-mist border border-line flex items-center justify-center text-center font-mono text-[10px] text-faint leading-tight">
                  微信/支付宝
                  <br />演示码
                </div>
                <div className="flex-1">
                  <button
                    onClick={async () => {
                      const email = typeof window !== 'undefined' ? window.localStorage.getItem('intelEmail') || '' : ''
                      if (email) { try { await upgrade(email) } catch { /* 验证期容错: 失败也跳转, Dashboard 仍按后端真实 tier 渲染 */ } }
                      nav('/dashboard?upgraded=1')
                    }}
                    className="w-full inline-flex items-center justify-center gap-1.5 bg-brand text-white font-medium py-3 rounded-full transition-colors hover:bg-brandh cursor-pointer"
                  >
                    模拟支付成功 <ArrowRight size={15} weight="bold" />
                  </button>
                  <p className="text-[10.5px] text-faint text-center mt-2">演示环境 · 点击即模拟收款并开通</p>
                </div>
              </div>
            </div>
          </Reveal>
        </div>
      </div>
    </div>
  )
}
