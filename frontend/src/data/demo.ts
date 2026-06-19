import type { Intel, Decision, TimelineNode, TimelineTrend, Metric } from '../types'

export const SUB = { topic: '墨西哥 · 鞋类 关税', email: 'demo@test.com' }

export const METRICS: Metric[] = [
  { value: 14, unit: '个', label: '监测信源 · 官方5·权威6' },
  { value: 37, unit: '条', label: '累计情报' },
  { value: 6, unit: '条', label: '本周新增', accent: true },
  { value: 41, unit: '%', label: '官方一手占比' },
]

export const HEARTBEAT = { lastCrawl: '12 分钟前', next: '3h', official: 5, authoritative: 6, newCount: 6 }

export const CONCLUSION =
  '本批情报显示对华鞋类进口成本被系统性抬高,最该先动的是核算现有成品鞋进口的落地成本与报价;本地组装替代与新关税体系属中期布局。'

export const DECISIONS: Decision[] = [
  {
    theme: '对华鞋类反倾销/反补贴税',
    judgment: '2025年9月起对华鞋类加征反倾销+反补贴税,每双 0.54–22.50 美元、为期五年,低于 22.58 美元/双参考价者适用。',
    impact: '直接抬高成品鞋进口落地成本',
    priority: '高',
    action: '若你有在途或计划进口的对华成品鞋,则建议立即按参考价测算加税后的落地成本与毛利,评估是否调整报价或切换货源。',
    links: [{ label: '反倾销终裁', to: 'e1' }, { label: '商会回应', to: 'e5' }],
  },
  {
    theme: '2026 新关税体系',
    judgment: '对无自贸协定国家最高 50% 关税,涵盖 17 类(含鞋/纺织/汽车/玩具)。',
    impact: '影响无 FTA 产地的整体进口成本',
    priority: '中高',
    action: '若你的供应链依赖无自贸协定国家,则建议核对产品归类是否落在 17 类内,并评估产地切换或本地组装的可行性。',
    links: [{ label: '关税清单', to: 'e2' }],
  },
  {
    theme: '进口暴跌 · 生产模式转变',
    judgment: '2026年1-2月成品鞋进口同比 -62%,鞋类零部件进口 +104%,显示本地组装正替代成品进口。',
    impact: '影响中长期货源与履约模式',
    priority: '中',
    action: '若你以成品进口为主,则建议评估本地组装/半成品进口路径,纳入未来供应链规划。',
    links: [{ label: '进口数据', to: 'e3' }],
  },
]

export const TL_EFFECTIVE: TimelineNode[] = [
  {
    date: '2025-09-03',
    title: '对华鞋类反倾销定额税生效',
    significance: '现行必须遵守:每双 0.54–22.50 美元,核对在售/在途成品鞋是否已按新税成本核价。',
    links: [{ label: '反倾销终裁', to: 'e1' }],
  },
  {
    date: '2026-01-01',
    title: '2026 新关税体系生效',
    significance: '无 FTA 国家进口成本阶梯上升,确认产品归类与现有报价是否已覆盖加征成本。',
    links: [{ label: '关税清单', to: 'e2' }],
  },
]

export const TL_UPCOMING: TimelineNode[] = [
  {
    date: '2026-07',
    title: '电商进口税细则拟落地',
    significance: '即将生效:测算小额包裹税负变化对 DTC 履约毛利的影响,提前排预算。',
    links: [{ label: '进口数据', to: 'e3' }],
    pending: true,
  },
]

export const TL_TRENDS: TimelineTrend[] = [
  {
    title: '本地组装替代成品进口',
    significance: '成品鞋进口腰斩、零部件进口翻倍,未来 6–12 个月评估近岸/本地组装是否更优。',
  },
]

export const TRAJECTORY =
  '政策持续收紧,进口萎缩、转向本地化组装。卖家应预期更高关税与更严原产地核查,考虑本地生产或经自贸协定国转运。'

export const INTEL: Intel[] = [
  {
    id: 'e1', cat: '关税', tier: 4, ageDays: 2, ageLabel: '2天前', isNew: true,
    title: '墨西哥对中国鞋类加征反倾销税(终裁)',
    fact: '每双 0.54–22.50 美元,为期五年。',
    summary: '经济部 9 月 3 日在联邦公报(DOF)发布终裁,对原产中国的鞋类按企业征收定额反倾销税:低于 22.58 美元/双参考价的进口适用,Bidibi 0.54、Apache 4.69、Yaxin 22.50 美元/双。调查自 2024 年 4 月启动,旨在制止倾销、保护本土制鞋业。',
    source: 'dof.gob.mx',
  },
  {
    id: 'e2', cat: '关税', tier: 4, ageDays: 5, ageLabel: '5天前', isNew: true,
    title: '2026 年关税清单:无自贸协定国家最高 50%',
    fact: '涵盖 17 类商品,含鞋、纺织、汽车、玩具。',
    summary: 'DOF 12 月 29 日刊载 LIGIE 修订法令,对无贸易协定来源国按品类阶梯加税,鞋类位列其中,2026 年 1 月 1 日生效。被视为墨西哥从「低关税」转向「防御性」贸易政策的拐点。',
    source: 'dof.gob.mx',
  },
  {
    id: 'e3', cat: '经济', tier: 3, ageDays: 8, ageLabel: '1周前',
    title: '1-2 月成品鞋进口同比 -62%,零部件 +104%',
    fact: '成品进口腰斩,零部件激增 → 本地组装替代。',
    summary: '权威财经媒体援引海关数据:反倾销税与新关税叠加后,中国成品鞋进口骤降,而鞋类零部件进口翻倍,显示进口商转向「本地组装」以规避成品高税,供应链向近岸迁移。',
    source: 'elfinanciero.com.mx',
  },
  {
    id: 'e4', cat: '电商', tier: 3, ageDays: 9, ageLabel: '1周前',
    title: '电商小包裹 33.5% 进口税,直击 Shein / Temu',
    fact: '跨境小包裹统一征税,低价直邮模式承压。',
    summary: '针对来自无协定国家的电商小额包裹征收 33.5% 税率,压缩 Shein、Temu 的低价直邮空间,卖家需重估清关成本与定价,或转向本地备货。',
    source: 'expansion.mx',
  },
  {
    id: 'e5', cat: '行业', tier: 2, ageDays: 14, ageLabel: '2周前',
    title: '制鞋商会 CICEG:终裁是行业里程碑',
    fact: '本土制鞋业公开支持,呼吁加强原产地核查。',
    summary: '瓜纳华托制鞋商会发文称终裁「具历史意义」,并呼吁海关强化原产地与 HS 归类执法,防止转口规避。地方行业立场,反映本土产业诉求。',
    source: 'ciceg.org',
  },
  {
    id: 'e6', cat: '观点', tier: 1, ageDays: 21, ageLabel: '3周前',
    title: '业内观察:本地组装将成对墨出口主流',
    fact: '自媒体观点,供参考,未经一手核实。',
    summary: '出海博客分析认为,关税叠加后「成品出口墨西哥」窗口收窄,在墨设厂或与本地组装伙伴合作将成主流路径。属未核实来源,仅作趋势参考。',
    source: '自媒体 · 未核实',
  },
]

/** 监测信源(demo:墨西哥账号订阅的真实源)· 可信度分层。生产由 AI 发现填充。 */
export interface SourceItem {
  domain: string
  name: string
  tier: 'official' | 'authority' | 'local' | 'self'
  rss: boolean
}
export const SOURCES: SourceItem[] = [
  { domain: 'dof.gob.mx', name: '墨西哥联邦公报 DOF', tier: 'official', rss: false },
  { domain: 'anam.gob.mx', name: '墨西哥海关总署 ANAM', tier: 'official', rss: true },
  { domain: 'sat.gob.mx', name: '墨西哥税务总局 SAT', tier: 'official', rss: false },
  { domain: 'elfinanciero.com.mx', name: 'El Financiero', tier: 'authority', rss: true },
  { domain: 'eleconomista.com.mx', name: 'El Economista', tier: 'authority', rss: true },
  { domain: 'expansion.mx', name: 'Expansión', tier: 'local', rss: true },
]
