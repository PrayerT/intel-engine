import { useNavigate } from 'react-router-dom'
import { ArrowRight } from '@phosphor-icons/react'
import { Header } from '../components/Header'
import { Footer } from '../components/Footer'
import { Reveal } from '../components/Reveal'
import { HeroShot } from '../components/HeroShot'
import { STEPS, EXPANSION, PRICE } from '../data/site'
import { TL_EFFECTIVE, TL_UPCOMING } from '../data/demo'

/* ---- 各 step 的配套视觉(克制,呼应 hero 的产品照语言) ---- */

function KeywordVisual() {
  return (
    <div className="rounded-[20px] bg-surface p-6 w-full max-w-[400px]" style={{ boxShadow: 'rgba(29,29,31,.07) 0 24px 60px' }}>
      <div className="font-mono text-[11px] text-faint mb-3 tracking-wide">你的订阅</div>
      <div className="flex items-center gap-2.5 border border-line rounded-[12px] px-4 py-3.5 mb-4">
        <span className="w-1.5 h-1.5 rounded-full bg-brand pulse-dot" />
        <span className="text-[15px] text-ink">鞋类 关税</span>
      </div>
      <div className="flex flex-wrap gap-2">
        {EXPANSION.slice(0, 4).map((t) => (
          <span key={t} className="text-[12px] rounded-full px-3 py-1.5 bg-brand/6 text-brand border border-brand/15">
            {t}
          </span>
        ))}
      </div>
    </div>
  )
}

function TierVisual() {
  const rows: { label: string; w: string; brand?: boolean; o?: number }[] = [
    { label: '官方公报 · DOF', w: '100%', brand: true },
    { label: '权威财经媒体', w: '76%', o: 0.55 },
    { label: '地方 / 行业商会', w: '52%', o: 0.35 },
    { label: '自媒体 · 未核实', w: '34%', o: 0.2 },
  ]
  return (
    <div className="rounded-[20px] bg-white/5 p-7 w-full max-w-[400px]">
      <div className="font-mono text-[11px] text-white/50 mb-4 tracking-wider">可信度分层</div>
      <div className="flex flex-col gap-3.5">
        {rows.map((r) => (
          <div key={r.label} className="flex items-center gap-3">
            <div className="h-2.5 rounded-full" style={{ width: r.w, background: r.brand ? 'var(--color-brandd)' : `rgba(255,255,255,${r.o})` }} />
            <span className="text-[12.5px] whitespace-nowrap" style={{ color: r.brand ? 'var(--color-brandd)' : `rgba(255,255,255,${Math.max(r.o ?? 0, 0.55)})` }}>
              {r.label}
            </span>
          </div>
        ))}
      </div>
    </div>
  )
}

function TimelineVisual() {
  const items = [...TL_EFFECTIVE, ...TL_UPCOMING].slice(0, 4)
  return (
    <div className="rounded-[20px] bg-surface p-6 w-full max-w-[400px]" style={{ boxShadow: 'rgba(29,29,31,.07) 0 24px 60px' }}>
      <div className="flex items-center gap-2 font-mono text-[11px] text-brand mb-5">
        <span className="w-1.5 h-1.5 rounded-full bg-brand pulse-dot" />
        实时监测中
      </div>
      <div className="relative pl-5">
        <span className="absolute left-[3px] top-1 bottom-1 w-px bg-line" />
        {items.map((m) => (
          <div key={m.date} className="relative pb-4 last:pb-0">
            <span className="absolute -left-5 top-1 w-2 h-2 rounded-full" style={{ background: 'var(--color-brand)' }} />
            <div className="font-mono text-[11px] text-faint tabular-nums">{m.date}</div>
            <div className="text-[13px] font-medium text-ink leading-snug">{m.title}</div>
          </div>
        ))}
      </div>
    </div>
  )
}

const VISUALS = [KeywordVisual, TierVisual, TimelineVisual]

/** 产品流程的一步,占满整屏。底色与左右随序号交替。 */
function FlowStep({ idx }: { idx: number }) {
  const step = STEPS[idx]
  const dark = idx % 2 === 1
  const flip = idx % 2 === 1
  const Visual = VISUALS[idx]
  return (
    <section
      className={`w-full min-h-[100dvh] flex items-center ${dark ? 'bg-night text-white' : 'bg-mist text-ink'}`}
      style={{ scrollSnapAlign: 'start' }}
    >
      <div className="max-w-[1120px] mx-auto px-6 py-24 w-full grid lg:grid-cols-2 gap-12 lg:gap-16 items-center">
        <Reveal className={flip ? 'lg:order-2' : ''}>
          <div
            className="font-disp font-semibold leading-none mb-3"
            style={{ fontSize: 'clamp(56px,9vw,120px)', color: dark ? 'rgba(79,179,158,.18)' : 'rgba(23,107,92,.13)' }}
          >
            {step.n}
          </div>
          <h2 className="font-disp font-semibold tracking-tight mb-5" style={{ fontSize: 'clamp(32px,5vw,56px)', lineHeight: 1.08, letterSpacing: '-0.02em' }}>
            {step.t}
          </h2>
          <p className={`text-[17px] leading-relaxed max-w-[38ch] ${dark ? 'text-white/70' : 'text-muted'}`}>{step.d}</p>
        </Reveal>
        <Reveal delay={0.12} className={`flex justify-center lg:justify-start ${flip ? 'lg:order-1' : ''}`}>
          <Visual />
        </Reveal>
      </div>
    </section>
  )
}

export function Landing() {
  const nav = useNavigate()
  // 登录前置:已登录(本地有邮箱)直接进分析页,未登录先去登录
  const enter = () => {
    const saved = typeof window !== 'undefined' ? window.localStorage.getItem('intelEmail') : ''
    nav(saved ? '/customize?email=' + encodeURIComponent(saved) : '/login')
  }

  return (
    <>
      <Header />

      {/* Hero(night) */}
      <section className="w-full min-h-[100dvh] flex items-center bg-night text-white overflow-hidden" style={{ scrollSnapAlign: 'start' }}>
        <div className="max-w-[1120px] mx-auto px-6 py-20 w-full">
          <div className="grid lg:grid-cols-[1fr_minmax(0,460px)] gap-12 lg:gap-10 items-center">
            <div>
              <div className="rise font-mono text-[12px] text-white/55 mb-5 tracking-wider" style={{ animationDelay: '0ms' }}>
                跨境外贸情报终端 · 多市场 · 多品类
              </div>
              <h1 className="rise font-disp font-semibold tracking-tight mb-6" style={{ fontSize: 'clamp(40px,6vw,68px)', lineHeight: 1.08, letterSpacing: '-0.02em', animationDelay: '80ms' }}>
                把你关心的外贸主题,
                <br />
                变成一个持续更新的<span className="text-brandd">情报雷达</span>
              </h1>
              <p className="rise text-white/70 mb-9 max-w-[52ch]" style={{ fontSize: 'clamp(16px,1.6vw,20px)', lineHeight: 1.5, animationDelay: '160ms' }}>
                输入一个关键词,AI 按可信度分层查信源、回填历史、实时监测——一站看全。
              </p>
              <div className="rise flex flex-wrap gap-3" style={{ animationDelay: '240ms' }}>
                <button
                  onClick={enter}
                  className="inline-flex items-center gap-1.5 bg-brand text-white font-medium px-6 py-3.5 rounded-full transition-colors hover:bg-brandh cursor-pointer"
                >
                  定制我的情报雷达 <ArrowRight size={16} weight="bold" />
                </button>
                <button onClick={() => nav('/upgrade')} className="inline-flex items-center px-6 py-3.5 rounded-full font-medium text-white/90 border border-white/25 transition-colors hover:border-white/60 hover:bg-white/5 cursor-pointer">
                  看能力与定价
                </button>
              </div>
            </div>
            <div className="flex justify-center lg:justify-end">
              <HeroShot />
            </div>
          </div>
        </div>
      </section>

      {/* 产品流程:一个 step 一页(全屏) */}
      {STEPS.map((_, i) => (
        <FlowStep key={i} idx={i} />
      ))}

      {/* 尾页 CTA(night)—— 定制入口:一个按钮 → 关键词分析页 */}
      <section className="w-full min-h-[100dvh] flex items-center bg-night text-white" style={{ scrollSnapAlign: 'start' }}>
        <div className="max-w-[720px] mx-auto px-6 py-20 text-center w-full">
          <Reveal>
            <h2 className="font-disp font-semibold tracking-tight mb-4" style={{ fontSize: 'clamp(32px,5vw,56px)', lineHeight: 1.1, letterSpacing: '-0.02em' }}>
              定制你自己的情报雷达
            </h2>
            <p className="text-white/70 mb-10 text-[16px] leading-relaxed">
              从一句话需求开始,AI 当场把它拆解、扩展,织成你的专属关键词网络。
            </p>
            <button
              onClick={enter}
              className="inline-flex items-center justify-center gap-2 bg-brand text-white font-medium text-[17px] px-9 py-4 rounded-full transition-colors hover:bg-brandh cursor-pointer mx-auto"
            >
              开始定制 <ArrowRight size={18} weight="bold" />
            </button>
            <div className="mt-7 text-[13px] text-white/45">
              免费看标题级预览 · 专业版 <span className="font-mono tabular-nums text-white/70">¥{PRICE.monthly}</span>/月 解锁完整摘要
            </div>
          </Reveal>
        </div>
      </section>

      <Footer />
    </>
  )
}
