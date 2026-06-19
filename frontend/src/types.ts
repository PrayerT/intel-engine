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

/** 决策优先级(当前决策分析:由信源权威度/时效/临近生效综合判定)。 */
export type Priority = '高' | '中高' | '中' | '低'

/** 一条「当前决策项」:本批情报指向同一经营动作时归并而成。 */
export interface Decision {
  theme: string           // 决策主题
  judgment: string        // 当前判断(陈述情报事实)
  impact: string          // 影响的业务环节/对象
  priority: Priority      // 处理优先级
  action: string          // 建议动作(条件句「若…则建议…」, 属 AI 推断)
  links: { label: string; to: string }[]   // 支撑情报(可点定位 feed)
}

/** 时间轴节点(已生效/即将生效层):date 为生效日(可空), pending=时点待确认。 */
export interface TimelineNode {
  date: string
  title: string
  significance: string
  links: { label: string; to: string }[]
  pending?: boolean
}

/** 趋势研判项(③ 战略判断层, 无具体日期)。 */
export interface TimelineTrend {
  title: string
  significance: string
}

export interface Metric {
  value: number
  unit: string
  label: string
  accent?: boolean
}
