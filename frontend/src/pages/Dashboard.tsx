import { useEffect, useState, useCallback } from 'react'
import { useSearchParams } from 'react-router-dom'
import { Header } from '../components/Header'
import { IdentityBand } from '../components/IdentityBand'
import { MetricsBar } from '../components/MetricsBar'
import { Heartbeat } from '../components/Heartbeat'
import { PaidBody } from '../components/PaidBody'
import { FreeBody } from '../components/FreeBody'
import { SourcePanel } from '../components/SourcePanel'
import { PriorityHeatmap } from '../components/PriorityHeatmap'
import { fetchDashboard, type DashboardData } from '../lib/api'
import type { Quadrant } from '../types'

function Notice({ title, body, cta, pulse }: {
  title: string; body: string
  cta?: { to?: string; label: string; onClick?: () => void }; pulse?: boolean
}) {
  return (
    <div className="max-w-[560px] mx-auto text-center" style={{ paddingTop: '13vh' }}>
      <div className="font-mono text-[12px] text-muted mb-2">
        <span className={`text-brand ${pulse ? 'pulse-dot inline-block' : ''}`}>●</span> 情报 Dashboard
      </div>
      <h1 className="font-disp text-[26px] font-semibold tracking-tight mb-2 text-ink">{title}</h1>
      <p className="text-[14px] text-muted mb-5">{body}</p>
      {cta && (cta.onClick ? (
        <button onClick={cta.onClick} className="inline-block bg-brand text-white font-semibold rounded-full px-6 py-2.5 cursor-pointer active:translate-y-px">{cta.label}</button>
      ) : (
        <a href={cta.to} className="inline-block bg-brand text-white font-semibold rounded-full px-6 py-2.5">{cta.label}</a>
      ))}
    </div>
  )
}

/** 付费用户的真实情报 Dashboard:按邮箱拉取后端 /api/dashboard,抓取中自动轮询。 */
export function Dashboard() {
  const [sp] = useSearchParams()
  const email = sp.get('email') || (typeof window !== 'undefined' ? window.localStorage.getItem('intelEmail') || '' : '')
  const upgraded = sp.get('upgraded') === '1'
  const [data, setData] = useState<DashboardData | null>(null)
  const [err, setErr] = useState(false)
  const [loading, setLoading] = useState(true)
  const [quad, setQuad] = useState<Quadrant | null>(null)   // 热力图选中的象限(筛选下方情报流)

  const load = useCallback(() => {
    if (!email) { setLoading(false); return }
    fetchDashboard(email)
      .then((d) => { setData(d); setErr(false) })
      .catch(() => setErr(true))
      .finally(() => setLoading(false))
  }, [email])

  useEffect(() => { load() }, [load])

  useEffect(() => {
    if (email && typeof window !== 'undefined') window.localStorage.setItem('intelEmail', email)
  }, [email])

  useEffect(() => { setQuad(null) }, [email])   // 切换订阅 -> 清空象限筛选

  // 抓取中:每 6s 轮询直到 ready / error
  useEffect(() => {
    if (!data?.exists) return
    if (data.status === 'pending' || data.status === 'populating') {
      const t = setInterval(load, 6000)
      return () => clearInterval(t)
    }
  }, [data, load])

  const tier: 'free' | 'paid' = data?.tier === 'paid' ? 'paid' : 'free'
  const populating = data?.exists && (data.status === 'pending' || data.status === 'populating')
  const ready = data?.exists && !populating
  const intelAll = data?.intel || []
  const shown = quad ? intelAll.filter((it) => it.quadrant === quad) : intelAll   // 象限筛选后的情报流

  return (
    <>
      <Header email={data?.email || email || undefined} onLight />
      <div className="max-w-[1200px] mx-auto px-6">
        {!email && <Notice title="请先登录" body="输入订阅邮箱即可进入你的专属情报 Dashboard。" cta={{ to: '/login', label: '去登录 →' }} />}
        {email && loading && <Notice title="加载中…" body="正在拉取你的情报雷达。" pulse />}
        {email && !loading && err && <Notice title="加载失败" body="后端连接异常,请稍后重试。" cta={{ label: '重试', onClick: () => { setLoading(true); load() } }} />}
        {email && !loading && !err && data && !data.exists && (
          <Notice title="你还没有订阅" body="填写一个需求,AI 会脑暴关键词、定向发现信源并抓取情报。" cta={{ to: '/customize', label: '开始定制 →' }} />
        )}

        {email && !loading && !err && populating && (
          <>
            <IdentityBand tier={tier} topic={data?.topic} email={data?.email} />
            <Notice title="正在为你抓取情报" body="AI 正在脑暴关键词、按可信度发现信源并抓取外贸情报,约 1–2 分钟。本页会自动刷新,无需操作。" pulse />
          </>
        )}

        {email && !loading && !err && ready && data && (
          <>
            {upgraded && (
              <div className="mt-4 rounded-[10px] px-4 py-2.5 text-[13px] text-brand" style={{ background: 'rgba(23,107,92,.08)', border: '1px solid #E6EBEA' }}>
                ✓ 已开通专业版 · 正在为你预热完整摘要 / 关联分析 / 时间轴
              </div>
            )}
            <IdentityBand tier={tier} topic={data.topic} email={data.email} />
            {tier === 'paid' && <MetricsBar metrics={data.metrics} />}
            <Heartbeat data={data.heartbeat} />
            <div className="grid grid-cols-1 lg:grid-cols-[1fr_308px] gap-7 pb-16">
              <main>
                {data.intel && data.intel.length > 0 ? (
                  <>
                    <PriorityHeatmap intel={intelAll} active={quad} onSelect={setQuad} />
                    {tier === 'paid'
                      ? <PaidBody intel={shown} correlation={data.correlation} timeline={data.timeline} />
                      : <FreeBody intel={shown} />}
                  </>
                ) : (
                  <div className="rounded-[12px] border border-line bg-surface p-8 text-center" style={{ marginTop: '2vh' }}>
                    <div className="font-mono text-[12px] text-muted mb-2"><span className="text-brand">●</span> 暂无情报</div>
                    <h3 className="font-disp text-[18px] font-semibold text-ink mb-2">本次未发现可用情报</h3>
                    <p className="text-[13.5px] text-muted mb-5 max-w-[420px] mx-auto leading-relaxed">
                      {data.expandNote || '系统未能为该需求发现可用信源。可尝试调整需求描述(更明确的产品 + 地区),系统会重新发现信源并抓取。'}
                    </p>
                    <a href={'/customize?email=' + encodeURIComponent(data.email || email)}
                       className="inline-block bg-brand text-white font-semibold rounded-full px-6 py-2.5 cursor-pointer active:translate-y-px">
                      调整我的需求 →
                    </a>
                  </div>
                )}
              </main>
              <div className="space-y-7">
                <div className="bg-surface border border-line rounded-[12px] p-4 sticky top-[74px]">
                  <h4 className="font-disp text-[13px] font-semibold mb-2">我的需求</h4>
                  <p className="text-[12px] text-muted mb-3 leading-relaxed">在分析页增删需求句、查看关键词网络,保存后自动重新发现信源并抓取。</p>
                  <a
                    href={'/customize?email=' + encodeURIComponent(data.email || email)}
                    className="block text-center font-semibold py-2.5 border border-line bg-surface text-ink rounded-[10px] cursor-pointer active:translate-y-px hover:border-brand"
                  >
                    管理我的需求 →
                  </a>
                </div>
                <SourcePanel sources={data.sources || []} />
              </div>
            </div>
          </>
        )}
      </div>
    </>
  )
}
