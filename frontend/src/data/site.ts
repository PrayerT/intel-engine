export const PRICE = { monthly: 199, anchor: 399 }

/** 人工开通联系方式(占位微信号,后续替换为真实运营账号即可)。 */
export const CONTACT_WECHAT = 'intel-sentinel'

export const AI_ASSIST = {
  intent: '推测你在评估鞋类进入墨西哥市场的关税与合规风险。',
  terms: ['反倾销税', '原产地证', 'HS 6403', 'IMMEX 暂时进口', 'OXXO 支付', '清关代理'],
}

export const FEATURES = [
  { t: '关税 · 海关 · 税务', d: '反倾销/反补贴、LIGIE 税率、海关执法动向。' },
  { t: '品类进口规定', d: 'NOM 认证、进口许可、HS 归类与标签要求。' },
  { t: '物流 · 清关 · 支付', d: '清关时效、OXXO / SPEI、海外仓与近岸。' },
  { t: '电商平台规则', d: 'Mercado Libre / Amazon MX / TikTok Shop / Shein 政策。' },
]

export const STEPS = [
  { n: '01', t: '订阅你的关键词', d: '一个种子词即可。' },
  { n: '02', t: 'AI 按可信度分层查信源', d: '官方 > 权威媒体 > 地方 > 自媒体,探活验证。' },
  { n: '03', t: '历史回填 + 实时监测', d: '命中即进看板,工作日简报推送,关键事件当日提醒。' },
]

export interface PriceRow { cap: string; free: string | boolean; pro: string | boolean }
export const PRICING: PriceRow[] = [
  { cap: '情报条目', free: '标题级预览', pro: '完整中文摘要' },
  { cap: '关联分析(情报脉络)', free: false, pro: '跨条关联' },
  { cap: '政策时间轴', free: false, pro: '完整里程碑 + 走势研判' },
  { cap: '按可信度排序 / 只看官方以上', free: false, pro: true },
  { cap: '监测心跳 + 新增推送', free: '标题级·自助查看', pro: '工作日日简报 + 关键事件当日提醒' },
]

/** "定制你自己的主页" 输入关键词后,AI 实时联想出的监测方向(脑暴关键词集)。 */
export const EXPANSION = [
  'aranceles calzado China',
  'cuota compensatoria',
  'antidumping calzado',
  'IMMEX importación temporal',
  'NOM etiquetado calzado',
  'HS 6403 clasificación',
  'reglas de origen',
  'OXXO / SPEI pago',
  'Mercado Libre tarifas',
  'agente aduanal',
  'DOF decreto arancel',
  'TikTok Shop México',
]

export const GIVE = [
  { t: '完整中文摘要', d: '每条情报「发生了什么 + 对你意味着什么」,中文直达。' },
  { t: '关联脉络', d: '把零散公告连成一条主线,看清因果与影响。' },
  { t: '政策时间轴', d: '排出演进顺序与走势研判,预判下一步。' },
]

export const HAVE = [
  { t: '信源按可信度分层', d: '官方公报 > 权威媒体 > 地方 > 自媒体,逐条标注溯源。' },
  { t: '覆盖外贸全链路', d: '关税·海关·NOM·物流·OXXO/SPEI 支付·电商平台规则。' },
  { t: '一手来源', d: '直取墨西哥官方公报(DOF)与权威财经媒体。' },
]

export const EDGE = [
  { t: '需求驱动,不灌水', d: '只为你订阅的方向定向抓取,不堆无关信息。' },
  { t: '历史回填 + 实时监测', d: '既看清来路,又不错过任何新动态。' },
  { t: '省去西语门槛', d: '免翻墙、免翻译、免逐站盯守,中文一站看全。' },
]
