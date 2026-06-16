import type { Tier } from '../types'
import { TIER } from '../lib/tier'

/** 可信度计 ▰▰▰▱ —— 视觉一等公民。 */
export function TrustMeter({ tier }: { tier: Tier }) {
  const { color, label } = TIER[tier]
  return (
    <span className="inline-flex items-center gap-1.5">
      <span className="flex gap-[3px]">
        {[1, 2, 3, 4].map((i) => (
          <span
            key={i}
            className="w-[5px] h-[13px] rounded-[2px]"
            style={{ background: i <= tier ? color : '#E6EBEA' }}
          />
        ))}
      </span>
      <span className="font-mono text-[11px]" style={{ color }}>
        {label}
      </span>
    </span>
  )
}
