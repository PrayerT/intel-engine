import type { Intel, Thread, Milestone, Metric } from '../types'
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
  correlation?: { overview: string; threads: Thread[] } | null
  timeline?: { milestones: Milestone[]; trajectory: string } | null
}

/** 拉取某邮箱订阅的真实 Dashboard 数据。 */
export async function fetchDashboard(email: string): Promise<DashboardData> {
  const r = await fetch(API_BASE + '/api/dashboard?email=' + encodeURIComponent(email))
  if (!r.ok) throw new Error('dashboard http ' + r.status)
  return r.json()
}

/** 创建/更新订阅(form-urlencoded,CORS 简单请求,无需预检)。后端返回 HTML 重定向,此处忽略 body。 */
export async function subscribe(email: string, keywords: string, region: string): Promise<void> {
  const body = new URLSearchParams({ email, keywords, region })
  await fetch(API_BASE + '/subscribe', {
    method: 'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    body: body.toString(),
  })
}
