import { useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import { MagnifyingGlass } from '@phosphor-icons/react'

export function SearchBar({ initial = '' }: { initial?: string }) {
  const [q, setQ] = useState(initial)
  const nav = useNavigate()
  const go = (e: FormEvent) => {
    e.preventDefault()
    if (q.trim()) nav('/search?q=' + encodeURIComponent(q.trim()))
  }
  return (
    <form onSubmit={go} className="flex gap-2">
      <div className="flex-1 flex items-center gap-2 bg-surface border border-line rounded-[10px] px-3 focus-within:border-brand">
        <MagnifyingGlass size={16} className="text-faint" />
        <input
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder="鞋类 关税 · 电子产品进口 · TikTok Shop · OXXO 支付"
          className="flex-1 bg-transparent outline-none py-2.5 text-[14px] text-ink"
        />
      </div>
      <button className="bg-brand text-white font-semibold rounded-[10px] px-5 cursor-pointer active:translate-y-px">搜索</button>
    </form>
  )
}
