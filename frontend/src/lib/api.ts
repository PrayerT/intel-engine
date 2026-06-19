import type { Intel, Decision, TimelineNode, TimelineTrend, Metric } from '../types'
import type { SourceItem } from '../data/demo'

/** 后端 API base:生产由 VITE_API_BASE 注入(指向 intel-api 域名),开发留空走 vite 代理。 */
export const API_BASE = (import.meta.env.VITE_API_BASE as string) || ''

export interface HeartbeatData {
  lastCrawl: string
  next: string
  official: number
  authoritative: number
  newCount: number
}

export interface DashboardData {
  exists: boolean
  email?: string
  status?: 'pending' | 'populating' | 'ready' | 'error'
  tier?: 'free' | 'paid'
  topic?: string
  regions?: string[]
  expandNote?: string
  expanded?: string[]
  intel?: Intel[]
  sources?: SourceItem[]
  metrics?: Metric[]
  heartbeat?: HeartbeatData
  correlation?: { conclusion: string; decisions: Decision[] } | null
  timeline?: { trajectory: string; effective: TimelineNode[]; upcoming: TimelineNode[]; trends: TimelineTrend[] } | null
}

/** 拉取某邮箱订阅的真实 Dashboard 数据。 */
export async function fetchDashboard(email: string): Promise<DashboardData> {
  const r = await fetch(API_BASE + '/api/dashboard?email=' + encodeURIComponent(email))
  if (!r.ok) throw new Error('dashboard http ' + r.status)
  return r.json()
}

/** 创建/更新订阅:发送【完整句子列表】(换行拼接,form-urlencoded,CORS 简单请求)。后端返回 HTML 重定向,此处忽略 body。 */
export async function subscribe(email: string, sentences: string[], regions: string[] = []): Promise<void> {
  const body = new URLSearchParams({ email, sentences: sentences.join('\n'), region: regions.join(',') })
  await fetch(API_BASE + '/subscribe', {
    method: 'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    body: body.toString(),
  })
}

/** 验证期「模拟支付成功」:真正写后端 entitlements=paid(form-urlencoded 简单请求,避免 CORS 预检)。 */
export async function upgrade(email: string): Promise<void> {
  const body = new URLSearchParams({ email })
  await fetch(API_BASE + '/api/upgrade', {
    method: 'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    body: body.toString(),
  })
}

export interface RequirementsData {
  exists: boolean
  sentences: string[]
  status?: string
}

/** 拉取某邮箱订阅的句子列表(轻量,供定制页回填)。 */
export async function fetchRequirements(email: string): Promise<RequirementsData> {
  const r = await fetch(API_BASE + '/api/requirements?email=' + encodeURIComponent(email))
  if (!r.ok) throw new Error('requirements http ' + r.status)
  return r.json()
}
