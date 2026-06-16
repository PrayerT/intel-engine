import { useSearchParams } from 'react-router-dom'
import { Header } from '../components/Header'
import { IdentityBand } from '../components/IdentityBand'
import { MetricsBar } from '../components/MetricsBar'
import { Heartbeat } from '../components/Heartbeat'
import { PaidBody } from '../components/PaidBody'
import { FreeBody } from '../components/FreeBody'
import { ManageAside } from '../components/ManageAside'
import { SourcePanel } from '../components/SourcePanel'
import { SUB, SOURCES } from '../data/demo'

/** Dashboard 状态机外壳:?tier=free → 免费视图,否则付费视图。 */
export function Dashboard() {
  const [sp] = useSearchParams()
  const tier: 'free' | 'paid' = sp.get('tier') === 'free' ? 'free' : 'paid'
  const upgraded = sp.get('upgraded') === '1'

  return (
    <>
      <Header email={SUB.email} onLight />
      <div className="max-w-[1200px] mx-auto px-6">
        {upgraded && (
          <div className="mt-4 rounded-[10px] px-4 py-2.5 text-[13px] text-brand" style={{ background: 'rgba(23,107,92,.08)', border: '1px solid #E6EBEA' }}>
            ✓ 已开通专业版 · 正在为你预热完整摘要 / 关联分析 / 时间轴
          </div>
        )}
        <IdentityBand tier={tier} />
        {tier === 'paid' && <MetricsBar />}
        <Heartbeat />
        <div className="grid grid-cols-1 lg:grid-cols-[1fr_308px] gap-7 pb-16">
          <main>{tier === 'paid' ? <PaidBody /> : <FreeBody />}</main>
          <div className="space-y-7">
            <ManageAside />
            <SourcePanel sources={SOURCES} />
          </div>
        </div>
      </div>
    </>
  )
}
