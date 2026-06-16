import { useState } from 'react'
import { subscribe } from '../lib/api'

/** 调整 / 重抓:把当前订阅的地区+关键词回填,改完调 /subscribe 重新脑暴抓取。 */
export function ManageAside({ email, region = '墨西哥', keywords = '' }: { email?: string; region?: string; keywords?: string }) {
  const [r, setR] = useState(region)
  const [kw, setKw] = useState(keywords)
  const [busy, setBusy] = useState(false)

  const submit = async () => {
    if (!email || !kw.trim() || busy) return
    setBusy(true)
    try {
      await subscribe(email, kw.trim(), r.trim())
    } catch { /* 忽略,后端已异步触发重抓 */ }
    window.location.href = '/dashboard?email=' + encodeURIComponent(email)
  }

  return (
    <aside>
      <div className="bg-surface border border-line rounded-[12px] p-4 sticky top-[74px]">
        <h4 className="font-disp text-[13px] font-semibold mb-3">调整 / 重抓关键词</h4>
        <div className="mb-[11px]">
          <label className="block text-[11.5px] text-muted mb-1">国家 / 地区</label>
          <input
            value={r}
            onChange={(e) => setR(e.target.value)}
            placeholder="如:墨西哥 / 中东 / 美国"
            className="w-full px-2.5 py-2 border border-line rounded-[10px] bg-canvas text-ink focus:outline-none focus:border-brand"
          />
        </div>
        <div className="mb-[11px]">
          <label className="block text-[11.5px] text-muted mb-1">关键词</label>
          <input
            value={kw}
            onChange={(e) => setKw(e.target.value)}
            placeholder="如:鞋类 关税 进口"
            className="w-full px-2.5 py-2 border border-line rounded-[10px] bg-canvas text-ink focus:outline-none focus:border-brand"
          />
        </div>
        <button
          onClick={submit}
          disabled={!email || !kw.trim() || busy}
          className="w-full font-semibold py-2.5 border border-line bg-surface text-ink rounded-[10px] cursor-pointer active:translate-y-px hover:border-brand disabled:opacity-50 disabled:cursor-not-allowed"
        >
          {busy ? '提交中…' : '更新并重抓'}
        </button>
        <p className="text-[11px] text-faint mt-2.5 leading-relaxed">
          更新后将重新脑暴检索词、按可信度分层查找信源,并回填历史 + 重启监测。约 1–2 分钟。
        </p>
      </div>
    </aside>
  )
}
