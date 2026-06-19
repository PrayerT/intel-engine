export type Tier = 1 | 2 | 3 | 4 // 1自媒体 2地方 3权威 4官方

/** 艾森豪威尔象限码(后端按重要×紧急 AI 判定); 旧条目未分类时为 "" / undefined。 */
export type Quadrant = '重要紧急' | '重要不紧急' | '不重要紧急' | '不重要不紧急'

export interface Intel {
  id: string
  cat: string
  tier: Tier
  quadrant?: Quadrant | ''
  ageDays: number
  ageLabel: string
  isNew?: boolean
  title: string
  fact: string
  summary: string
  source: string
  url?: string   // 原文链接(后端 source_url);可空,空时条目不可点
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
