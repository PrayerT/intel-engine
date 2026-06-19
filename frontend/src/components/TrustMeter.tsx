import type { Tier } from '../types'
import { TIER, TIER_DARK } from '../lib/tier'

/** 可信度计 ▰▰▰▱ —— 视觉一等公民。onDark=true 用于深色 hero(提亮色 + 浅空格)。 */
export function TrustMeter({ tier, onDark = false }: { tier: Tier; onDark?: boolean }) {
  const { label } = TIER[tier]
  const color = onDark ? TIER_DARK[tier] : TIER[tier].color
  const empty = onDark ? 'rgba(255,255,255,.14)' : '#E6EBEA'
  return (
    <span className="inline-flex items-center gap-1.5">
      <span className="flex gap-[3px]">
        {[1, 2, 3, 4].map((i) => (
          <span
            key={i}
            className="w-[5px] h-[13px] rounded-[2px]"
            style={{ background: i <= tier ? color : empty }}
          />
        ))}
      </span>
      <span className="font-mono text-[11px]" style={{ color }}>
        {label}
      </span>
    </span>
  )
}
