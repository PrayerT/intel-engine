import type { Tier } from '../types'

/** 可信度四阶 → 颜色 + 文字(设计系统锁定值)。 */
export const TIER: Record<Tier, { color: string; label: string }> = {
  4: { color: '#0E3D35', label: '官方' },
  3: { color: '#3E726A', label: '权威' },
  2: { color: '#94A3B8', label: '地方' },
  1: { color: '#CBD8D4', label: '自媒体' },
}
