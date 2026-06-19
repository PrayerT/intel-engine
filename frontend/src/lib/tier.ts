import type { Tier } from '../types'

/** 可信度四阶 → 颜色 + 文字(设计系统锁定值)。 */
export const TIER: Record<Tier, { color: string; label: string }> = {
  4: { color: '#0E3D35', label: '官方' },
  3: { color: '#3E726A', label: '权威' },
  2: { color: '#94A3B8', label: '地方' },
  1: { color: '#CBD8D4', label: '自媒体' },
}

/** 暗底(深色 hero)上的可信度色 —— 由 TIER 提亮,保证近黑墨绿底上的对比。 */
export const TIER_DARK: Record<Tier, string> = {
  4: '#4FB39E',
  3: '#6FA89C',
  2: '#A9B6C7',
  1: '#CBD8D4',
}
