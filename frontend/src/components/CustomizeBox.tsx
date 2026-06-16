import { useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import { EXPANSION } from '../data/site'

type Phase = 'idle' | 'thinking' | 'ready'

/** 主页中央:定制你自己的主页 —— 关键词 → 实时联想 → 确认 → 进流程。 */
export function CustomizeBox() {
  const [kw, setKw] = useState('')
  const [phase, setPhase] = useState<Phase>('idle')
  const nav = useNavigate()

  const start = (e: FormEvent) => {
    e.preventDefault()
    if (!kw.trim()) return
    setPhase('thinking')
    setTimeout(() => setPhase('ready'), 900)
  }
  const confirm = () => nav('/login?kw=' + encodeURIComponent(kw.trim()))
  const reset = () => setPhase('idle')

  return (
    <div className="bg-surface border border-line rounded-[16px] p-6 text-left" style={{ boxShadow: '0 10px 36px rgba(19,33,30,.07)' }}>
      <div className="font-mono text-[12px] text-brand mb-2">● 定制你自己的主页</div>
      <form onSubmit={start} className="flex gap-2">
        <input
          value={kw}
          onChange={(e) => setKw(e.target.value)}
          disabled={phase !== 'idle'}
          placeholder="输入一个品类或主题,如:鞋类 关税"
          className="flex-1 px-4 py-3 text-[15px] border border-line rounded-[10px] bg-canvas text-ink focus:outline-none focus:border-brand disabled:opacity-60"
        />
        {phase === 'idle' && (
          <button className="bg-brand text-white font-semibold rounded-[10px] px-5 cursor-pointer active:translate-y-px whitespace-nowrap">
            生成我的情报雷达
          </button>
        )}
      </form>

      {phase === 'thinking' && (
        <div className="mt-5">
          <div className="text-[13px] text-muted mb-3 flex items-center gap-2">
            <span className="w-[7px] h-[7px] rounded-full bg-brand pulse-dot" />
            AI 正在为「{kw}」联想覆盖全链路的检索词…
          </div>
          <div className="flex flex-wrap gap-2">
            {[0, 1, 2, 3, 4, 5, 6, 7].map((i) => (
              <span key={i} className="h-7 w-24 bg-canvas rounded-[6px] animate-pulse" />
            ))}
          </div>
        </div>
      )}

      {phase === 'ready' && (
        <div className="mt-5">
          <div className="text-[13px] text-muted mb-3">
            为「<b className="text-ink">{kw}</b>」联想到这些监测方向(将按可信度分层抓取 官方 → 媒体):
          </div>
          <div className="flex flex-wrap gap-2 mb-5">
            {EXPANSION.map((t, i) => (
              <span
                key={t}
                className="rise text-[12px] rounded-[6px] px-2.5 py-1 border border-line text-brand"
                style={{ background: 'rgba(23,107,92,.05)', animationDelay: `${i * 55}ms` }}
              >
                {t}
              </span>
            ))}
          </div>
          <div className="flex items-center gap-4">
            <button onClick={confirm} className="bg-brand text-white font-semibold rounded-[10px] px-5 py-2.5 cursor-pointer active:translate-y-px">
              确认,生成我的雷达 →
            </button>
            <button onClick={reset} className="text-[13px] text-muted hover:text-ink cursor-pointer">重新输入</button>
          </div>
        </div>
      )}
    </div>
  )
}
