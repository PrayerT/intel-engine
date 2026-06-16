import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { AI_ASSIST } from '../data/site'

/** 搜索页右栏:AI 解读 + 推荐词(异步填充,先骨架)。 */
export function AiPanel({ q }: { q: string }) {
  const [data, setData] = useState<typeof AI_ASSIST | null>(null)
  useEffect(() => {
    setData(null)
    const t = setTimeout(() => setData(AI_ASSIST), 900)
    return () => clearTimeout(t)
  }, [q])

  return (
    <div className="bg-surface border border-line rounded-[12px] p-4 mt-4">
      <h4 className="font-disp text-[13px] font-semibold mb-2 flex items-center gap-2">
        <span className="text-brand">◆</span> AI 解读「{q}」
      </h4>
      {data ? (
        <p className="text-[12.5px] text-muted mb-3">{data.intent}</p>
      ) : (
        <div className="space-y-2 mb-3">
          <div className="h-3 bg-canvas rounded animate-pulse" />
          <div className="h-3 w-2/3 bg-canvas rounded animate-pulse" />
        </div>
      )}
      <div className="text-[12px] font-semibold text-muted mb-2">推荐细分词</div>
      <div className="flex flex-wrap gap-2">
        {data
          ? data.terms.map((t) => (
              <Link
                key={t}
                to={'/search?q=' + encodeURIComponent(t)}
                className="text-[12px] rounded-[6px] px-2.5 py-1 border border-line text-brand hover:bg-[rgba(23,107,92,.06)]"
              >
                {t}
              </Link>
            ))
          : [0, 1, 2, 3, 4].map((i) => <span key={i} className="h-6 w-16 bg-canvas rounded-[6px] animate-pulse" />)}
      </div>
      <p className="text-[11px] text-faint mt-3">AI 生成 · 仅供检索参考</p>
    </div>
  )
}
