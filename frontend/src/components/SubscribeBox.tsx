import { type FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'

/** 搜索页右栏:订阅当前关键词(转化主 CTA)。 */
export function SubscribeBox({ q }: { q: string }) {
  const nav = useNavigate()
  const sub = (e: FormEvent) => {
    e.preventDefault()
    nav('/dashboard?tier=free')
  }
  return (
    <div className="bg-surface border border-line rounded-[12px] p-4">
      <h3 className="font-disp text-[14px] font-semibold mb-1">订阅「{q}」</h3>
      <p className="text-[12px] text-muted mb-3">把这个关键词存为情报雷达,命中的新动态自动汇总到 Dashboard。</p>
      <form onSubmit={sub}>
        <label className="block text-[11.5px] text-muted mb-1">国家 / 地区</label>
        <select className="w-full px-2.5 py-2 mb-2.5 border border-line rounded-[10px] bg-canvas text-ink focus:outline-none focus:border-brand">
          <option>墨西哥</option>
          <option>巴西</option>
          <option>智利</option>
        </select>
        <label className="block text-[11.5px] text-muted mb-1">邮箱</label>
        <input
          type="email"
          required
          placeholder="you@example.com"
          className="w-full px-2.5 py-2 mb-3 border border-line rounded-[10px] bg-canvas text-ink focus:outline-none focus:border-brand"
        />
        <button className="w-full bg-brand text-white font-semibold py-2.5 rounded-[10px] cursor-pointer active:translate-y-px">订阅并进入 Dashboard</button>
      </form>
      <p className="text-[11px] text-faint mt-2.5">完整中文摘要 + 关联分析在 Dashboard 解锁 · 仅用于推送你订阅的情报</p>
    </div>
  )
}
