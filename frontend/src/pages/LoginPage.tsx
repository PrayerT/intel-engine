import { useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import { Header } from '../components/Header'

export function LoginPage() {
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
        <div className="font-mono text-[12px] text-muted mb-2">
          <span className="text-brand">●</span> 登录
        </div>
        <h1 className="font-disp text-[26px] font-semibold tracking-tight mb-2">
          登录,定制你的专属情报雷达
        </h1>
        <p className="text-[13px] text-muted mb-5">
          输入订阅邮箱即可进入,无需密码。登录后描述你的外贸需求,AI 当场拆解成关键词情报网络。
        </p>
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
            {busy ? '进入中…' : '进入'}
          </button>
        </form>
        <p className="text-[11.5px] text-faint mt-3">仅用于推送你订阅的情报 · 不发垃圾邮件 · 随时可退订</p>
      </div>
    </>
  )
}
