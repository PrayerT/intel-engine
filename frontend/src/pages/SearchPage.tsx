import { useSearchParams } from 'react-router-dom'
import { Header } from '../components/Header'
import { Footer } from '../components/Footer'
import { SearchBar } from '../components/SearchBar'
import { IntelEntry } from '../components/IntelEntry'
import { SubscribeBox } from '../components/SubscribeBox'
import { AiPanel } from '../components/AiPanel'
import { INTEL } from '../data/demo'

export function SearchPage() {
  const [sp] = useSearchParams()
  const q = sp.get('q') || ''
  const results = q ? INTEL : []

  return (
    <>
      <Header />
      <div className="max-w-[1200px] mx-auto px-6 pt-6">
        <SearchBar initial={q} />
        <div className="flex items-center justify-between mt-6 mb-1 border-b border-line pb-2">
          <h2 className="text-[20px] font-disp font-semibold tracking-tight">「{q}」相关情报</h2>
          <span className="font-mono text-[12px] text-faint tabular-nums">{results.length} 条 · 标题级预览</span>
        </div>
        <p className="text-[12px] text-faint mb-3">免费档显示标题与来源;完整摘要 + 关联分析 + 时间轴在订阅后的 Dashboard 解锁。</p>
        <div className="grid grid-cols-1 lg:grid-cols-[1fr_340px] gap-8 pb-10">
          <div>
            {results.length > 0 ? (
              results.map((it) => <IntelEntry key={it.id} it={it} free />)
            ) : (
              <div className="border border-dashed border-line rounded-[12px] p-8 text-center">
                <p className="mb-2 text-ink">暂无「{q}」命中情报。</p>
                <p className="text-[12.5px] text-faint max-w-[46ch] mx-auto">
                  订阅后我们会为这个词脑暴整套西语检索词、定向抓取墨西哥官方公报与权威媒体,命中即进你的 Dashboard。
                </p>
              </div>
            )}
          </div>
          <div>
            {q && <SubscribeBox q={q} />}
            {q && <AiPanel q={q} />}
          </div>
        </div>
      </div>
      <Footer />
    </>
  )
}
