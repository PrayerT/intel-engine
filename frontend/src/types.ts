export type Tier = 1 | 2 | 3 | 4 // 1自媒体 2地方 3权威 4官方

export interface Intel {
  id: string
  cat: string
  tier: Tier
  ageDays: number
  ageLabel: string
  isNew?: boolean
  title: string
  fact: string
  summary: string
  source: string
}

export interface Thread {
  theme: string
  insight: string
  tier: Tier
  links: { label: string; to: string }[]
}

export interface Milestone {
  date: string
  tier: Tier
  title: string
  sig: string
}

export interface Metric {
  value: number
  unit: string
  label: string
  accent?: boolean
}
