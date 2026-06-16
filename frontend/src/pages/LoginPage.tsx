import { useState, type FormEvent } from 'react'
import { useSearchParams, useNavigate, Link } from 'react-router-dom'
import { Header } from '../components/Header'

export function LoginPage() {
  const [sp] = useSearchParams()
  const kw = sp.get('kw') || ''
  const nav = useNavigate()
  const [email, setEmail] = useState('')
  const [busy, setBusy] = useState(false)

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    const addr = email.trim()
    if (!addr || busy) return
    setBusy(true)
    window.localStorage.setItem('intelEmail', addr)
    // 登录后进定制页(分析界面登录前置);历史句子在定制页按 email 回填
    nav('/customize?email=' + encodeURIComponent(addr))
  }

  return (
    <>
      <Header onLight />
      <div className="max-w-[480px] mx-auto px-6" style={{ paddingTop: '12vh' }}>
        {kw && (
          <div className="rounded-[10px] px-3.5 py-2.5 mb-5 text-[12.5px] text-brand" style={{ background: 'rgba(23,107,92,.06)', border: '1px solid #E6EBEA' }}>
            ✓ 已为「{kw}」准备情报,留个邮箱即可进入
          </div>
        )}
        <div className="font-mono text-[12px] text-muted mb-2">
          <span className="text-brand">●</span> {kw ? '最后一步' : '登录'}
        </div>
        <h1 className="font-disp text-[26px] font-semibold tracking-tight mb-2">
          {kw ? '留个邮箱,生成你的情报 Dashboard' : '进入你的专属情报 Dashboard'}
        </h1>
        <p className="text-[13px] text-muted mb-5">输入订阅邮箱即可进入,无需密码。我们只用它给你推送命中的新动态。</p>
        <form onSubmit={submit} className="flex gap-2">
          <input
            type="email"
            required
            autoFocus
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="you@example.com"
            className="flex-1 px-3 py-2.5 border border-line rounded-[10px] bg-surface text-ink focus:outline-none focus:border-brand"
          />
          <button disabled={busy} className="bg-brand text-white font-semibold rounded-[10px] px-5 cursor-pointer active:translate-y-px disabled:opacity-50 disabled:cursor-not-allowed">
            {busy ? '生成中…' : kw ? '生成' : '进入'}
          </button>
        </form>
        <p className="text-[11.5px] text-faint mt-3">仅用于推送你订阅的情报 · 不发垃圾邮件 · 随时可退订</p>
        <div className="border-t border-line mt-6 pt-4 text-[12.5px]">
          <Link to="/customize" className="text-brand">还没订阅?去描述你的需求并生成情报 →</Link>
        </div>
      </div>
    </>
  )
}
