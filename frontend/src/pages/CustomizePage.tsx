import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type PointerEvent as ReactPointerEvent,
} from 'react'
import { useSearchParams, useNavigate } from 'react-router-dom'
import { ArrowRight, FloppyDisk, ArrowCounterClockwise, X } from '@phosphor-icons/react'
import { motion, AnimatePresence, useReducedMotion } from 'motion/react'
import { Header } from '../components/Header'
import { fetchRequirements, subscribe } from '../lib/api'
import {
  mergeAnalyses, buildGraph, layoutGraph, dashFor, marketsOf, marketColor,
  newStreamAcc, parseStreamLine, accToAIData,
  type AIData, type AIGroup, type Graph, type GraphNode, type PlacedNode,
} from '../lib/radar'

/* ============================================================================
 * 关键词分析页 —— 多句累积管理器 + 圈结构情报网络
 *
 * 多句需求 → 登录门控 → 邮箱回填已有句子 → 新增/删除句子 →
 * 逐圈发射动画 → 单张合并圈结构图 → subscribe 保存 → 跳转 Dashboard。
 *
 * Phase 状态机:
 *   idle    待输入(漂浮示例气泡 + 输入框)
 *   shred   碎纸(整句逐字/分词精确散裂飞散)
 *   clean   清洗(停用词变灰湮灭)
 *   reveal  逐圈发射(新句子数据发射 ring 1..K)
 *   web     成网(完整图 + 句子列表管理 + 保存)
 * ==========================================================================*/

type Phase = 'idle' | 'shred' | 'clean' | 'reveal' | 'web'

/** 步骤条:阶段顺序 / 短标签 / 底部进度轨道百分比。 */
const PHASE_ORDER: ReadonlyArray<Phase> = ['idle', 'shred', 'clean', 'reveal', 'web']
const STEP_SHORT: Record<Phase, string> = {
  idle: '00 等待', shred: '01 分词', clean: '02 清洗', reveal: '03 发射', web: '04 成网',
}
const PROGRESS_PCT: Record<Phase, number> = { idle: 0, shred: 20, clean: 45, reveal: 70, web: 100 }

/* ----------------------------------------------------------------- 静态数据 */

/** 漂浮示例气泡 / placeholder 轮播源。 */
const SAMPLES: ReadonlyArray<string> = [
  '我想出口小商品到中东',
  '我想做美国的 3D 打印农场',
  '想把家具卖到墨西哥',
  '做拉美的新能源配件',
  '我想搞东南亚预制菜',
  '出口宠物用品到欧洲',
  '我想做巴西的美妆代理',
  '我想做墨西哥的鞋子市场',
]

/** 气泡固定漂浮位(百分比),无规则分布于输入框四周,避开正中。 */
const BUBBLE_SPOTS: ReadonlyArray<{ top: string; left: string }> = [
  { top: '15%', left: '11%' },
  { top: '21%', left: '76%' },
  { top: '40%', left: '5%' },
  { top: '31%', left: '89%' },
  { top: '71%', left: '9%' },
  { top: '79%', left: '72%' },
  { top: '63%', left: '92%' },
  { top: '87%', left: '33%' },
]

/** 停用词表(清洗阶段过滤的口语虚词)。 */
const STOPWORDS = new Set<string>([
  '我', '想', '做', '的', '了', '吗', '呢', '在', '把', '和', '与', '这', '那',
  '要', '会', '能', '可以', '一个', '到', '有', '将', '搞', '弄', '想做', '我想',
  '们', '他', '她', '它', '个', '些', '为', '让', '是', '就', '也', '都', '去', '来',
])

/** 内置小词典:贪婪最长匹配优先,让常见中文词整切而非逐字。 */
const DICT: ReadonlyArray<string> = [
  '小商品', '中东', '美国', '打印', '农场', '家具', '墨西哥', '拉美', '拉丁美洲',
  '新能源', '配件', '东南亚', '预制菜', '宠物用品', '宠物', '欧洲', '欧盟', '巴西',
  '美妆', '化妆品', '代理', '鞋子', '鞋类', '市场', '出口', '进口', '电商', '零售',
  '渠道', '关税', '港口', '认证', '物流', '清关', '支付', '品牌', '工厂', '迪拜',
  '供应链', '跨境', '合规', '标签', '平台', '锂电池', '光伏', '玩具', '建材',
]

interface RoundMap {
  /** 第一轮:细化替换为媒体/官方常用关键词。 */
  refine: string[]
  /** 第二轮:关联扩展(普通相关词)。 */
  relate: string[]
  /** 第二轮:隐藏 token(用户没想到但高相关,amber 标注)。 */
  hidden: string[]
}

/** 主样例精调三轮映射:墨西哥 / 鞋子 / 市场。 */
const PRESET: Record<string, RoundMap> = {
  墨西哥: {
    refine: ['墨西哥', 'DOF 公报'],
    relate: ['关税', '港口', 'LIGIE 税率'],
    hidden: ['IMMEX', '原产地证', 'OXXO 支付'],
  },
  鞋子: {
    refine: ['鞋类', '皮鞋', '拖鞋'],
    relate: ['NOM 认证', '反倾销', 'HS 6403'],
    hidden: ['反补贴', '配额'],
  },
  市场: {
    refine: ['电商', '零售', '渠道'],
    relate: ['Mercado Libre', 'Amazon MX'],
    hidden: ['TikTok Shop', 'SPEI'],
  },
}

/** 通用兜底扩展池(任意输入用);隐藏池为简洁中文盲点词,避免长西语串观感差。 */
const POOL_REFINE = ['市场调研', '政策法规', '行业报告', '准入门槛', '主流平台']
const POOL_RELATE = ['关税成本', '物流时效', '本地合规', '支付方式', '竞品分布']
const POOL_HIDDEN: ReadonlyArray<string> = ['原产地核查', '本地仓配', '认证周期', '汇率波动', '退货政策', '旺季排期']

/* ----------------------------------------------------------------- 分词逻辑 */

/** 贪婪最长匹配分词:连续 ASCII(英文/数字)整段保留,词典词整切,其余逐字。 */
function segment(raw: string): string[] {
  const s = raw.trim()
  const out: string[] = []
  let i = 0
  const maxLen = 5
  while (i < s.length) {
    const ch = s[i]
    if (/\s/.test(ch)) {
      i += 1
      continue
    }
    // 连续 ASCII 字母/数字/点(如 3D、Amazon、HS、6403)整段
    if (/[A-Za-z0-9]/.test(ch)) {
      let j = i
      while (j < s.length && /[A-Za-z0-9.]/.test(s[j])) j += 1
      out.push(s.slice(i, j))
      i = j
      continue
    }
    // 标点直接丢弃(分隔意义,不入 token)
    if (/[，。、,.!?！？；;：:（）()【】「」"'`~·\-—]/.test(ch)) {
      i += 1
      continue
    }
    // 词典贪婪最长匹配
    let matched = ''
    for (let len = Math.min(maxLen, s.length - i); len >= 2; len -= 1) {
      const cand = s.slice(i, i + len)
      if (DICT.includes(cand)) {
        matched = cand
        break
      }
    }
    if (matched) {
      out.push(matched)
      i += matched.length
      continue
    }
    out.push(ch) // 单字兜底
    i += 1
  }
  return out
}

/** 清洗后的有效根 token(去停用词、去重、保序,控制根数)。 */
function cleanRoots(tokens: string[]): string[] {
  const seen = new Set<string>()
  const roots: string[] = []
  for (const t of tokens) {
    if (STOPWORDS.has(t)) continue
    if (t.length < 1) continue
    if (seen.has(t)) continue
    seen.add(t)
    roots.push(t)
  }
  // 极端兜底:全被过滤(纯停用词输入)时保留首个非停用词或占位
  if (roots.length === 0) {
    const fallback = tokens.find((t) => !STOPWORDS.has(t)) || tokens[0] || '外贸'
    roots.push(fallback)
  }
  return roots.slice(0, 4) // 控制根数 → 总节点 ~16-24
}

/* ----------------------------------------------------------------- 辅助函数 */

/** AI 不可用时:用本地预设把根词映射成圈结构 AIData(refine→圈1, relate→圈2, hidden→圈3 且标盲点)。 */
function presetToAIData(roots: string[]): AIData {
  const groups: AIGroup[] = roots.map((root, idx) => {
    const m = PRESET[root] || {
      refine: [root, POOL_REFINE[idx % POOL_REFINE.length]],
      relate: [POOL_RELATE[idx % POOL_RELATE.length], POOL_RELATE[(idx + 1) % POOL_RELATE.length]],
      hidden: [POOL_HIDDEN[idx % POOL_HIDDEN.length], POOL_HIDDEN[(idx + 1) % POOL_HIDDEN.length]],
    }
    const rings = [m.refine, m.relate, m.hidden].filter((r) => r && r.length)
    return { root, kind: 'product' as const, rings, blindspots: m.hidden || [] }
  })
  return { roots, groups }
}

/** 后端 API base:生产由 VITE_API_BASE 注入(OSS+CDN 部署时指向 intel-api 域名),开发留空走 vite 代理。 */
const API_BASE = (import.meta.env.VITE_API_BASE as string) || ''

/** 调后端 AI 分析;空结果或失败则抛错(调用方回退本地预设)。 */
async function fetchAnalyze(sentence: string, region = ''): Promise<AIData> {
  const r = await fetch(API_BASE + '/api/analyze?q=' + encodeURIComponent(sentence) + (region ? '&region=' + encodeURIComponent(region) : ''))
  if (!r.ok) throw new Error('analyze http ' + r.status)
  const d = await r.json()
  const groups: AIGroup[] = (Array.isArray(d.groups) ? d.groups : [])
    .filter((g: Partial<AIGroup>): g is AIGroup => !!g && typeof g.root === 'string' && !!g.root)
    .map((g: AIGroup & { country_codes?: string[] }) => ({
      root: g.root,
      kind: g.kind === 'region' ? 'region' : 'product',
      rings: Array.isArray(g.rings) ? g.rings.filter((x) => Array.isArray(x)) : [],
      blindspots: Array.isArray(g.blindspots) ? g.blindspots : [],
      countryCodes: Array.isArray(g.country_codes) ? g.country_codes : [],
    }))
  if (!groups.length) throw new Error('analyze empty')
  const roots: string[] = Array.isArray(d.roots) && d.roots.length ? d.roots : groups.map((g) => g.root)
  return { roots, groups }
}

interface ResolveResult {
  regions: string[]            // 句中已明确的全部地区(可多个);needs_completion 时为空
  source: 'explicit' | 'needs_completion'
  suggestions: string[]
  countryCodes: string[]
}

async function fetchResolveRegion(sentence: string, markets: string[]): Promise<ResolveResult> {
  const r = await fetch(API_BASE + '/api/resolve_region?q=' + encodeURIComponent(sentence) + '&markets=' + encodeURIComponent(markets.join(',')))
  if (!r.ok) throw new Error('resolve http ' + r.status)
  const d = await r.json()
  const regions = Array.isArray(d.regions) ? d.regions : (d.region ? [d.region] : [])
  return {
    regions,
    source: d.source === 'explicit' ? 'explicit' : 'needs_completion',
    suggestions: Array.isArray(d.suggestions) ? d.suggestions : [],
    countryCodes: Array.isArray(d.country_codes) ? d.country_codes : [],
  }
}

async function fetchRewrite(sentence: string, region: string): Promise<string> {
  const r = await fetch(API_BASE + '/api/rewrite?q=' + encodeURIComponent(sentence) + '&region=' + encodeURIComponent(region))
  if (!r.ok) throw new Error('rewrite http ' + r.status)
  const d = await r.json()
  return (d.sentence || sentence)
}

/** 流式分析:EventSource 收行 → 增量建 AIData,rAF 节流回调 onUpdate。返回最终 AIData。
 *  断流/不支持且无任何数据 → reject(上层回退阻塞 fetchAnalyze)。 */
function streamAnalyze(sentence: string, region: string, onUpdate: (d: AIData) => void): Promise<AIData> {
  return new Promise((resolve, reject) => {
    if (typeof EventSource === 'undefined') { reject(new Error('no EventSource')); return }
    const acc = newStreamAcc()
    const url = API_BASE + '/api/analyze/stream?q=' + encodeURIComponent(sentence) + (region ? '&region=' + encodeURIComponent(region) : '')
    const es = new EventSource(url)
    let settled = false
    let raf = 0
    let dirty = false
    const flush = () => { raf = 0; if (dirty) { dirty = false; onUpdate(accToAIData(acc)) } }
    const schedule = () => { if (!raf) raf = requestAnimationFrame(flush) }
    const finish = () => {
      if (settled) return
      settled = true
      es.close()
      if (raf) cancelAnimationFrame(raf)
      onUpdate(accToAIData(acc))
      resolve(accToAIData(acc))
    }
    es.addEventListener('line', (e) => {
      if (parseStreamLine((e as MessageEvent).data, acc)) { dirty = true; schedule() }
    })
    es.addEventListener('done', finish)
    es.onerror = () => {
      if (acc.order.length) { finish() }                 // 已有数据 → 当完成
      else if (!settled) { settled = true; es.close(); if (raf) cancelAnimationFrame(raf); reject(new Error('stream error')) }
    }
  })
}

/* --------------------------------------------------------------- 字符散裂 */

/** 字符级散裂:碎纸阶段把整句拆成单字符 + 确定性散裂向量(精确错位)。 */
interface Shard {
  char: string
  token: string // 所属 token(用于清洗判定)
  tokenIndex: number
  dx: number
  dy: number
  rot: number
  isStop: boolean
}
function buildShards(tokens: string[]): Shard[] {
  const shards: Shard[] = []
  tokens.forEach((token, ti) => {
    const isStop = STOPWORDS.has(token)
    const chars = Array.from(token)
    chars.forEach((char, ci) => {
      const seed = ti * 7 + ci * 13 + 5
      // 确定性伪随机散裂向量(冷静精密的错位)
      const dx = ((seed * 53) % 200) - 100 // -100 ~ 99 px
      const dy = ((seed * 31) % 160) - 80 // -80 ~ 79 px
      const rot = ((seed * 17) % 36) - 18 // -18 ~ 17 deg
      shards.push({ char, token, tokenIndex: ti, dx, dy, rot, isStop })
    })
  })
  return shards
}

/* ------------------------------------------------------------------- 子组件 */

/** 单个气泡:缓慢轨道环绕漂移 + 周期性「爆裂重生」(鼓大破裂 → 换一条新示例冒出)。 */
function OrbitBubble({
  spot,
  seed,
  reduced,
  onPick,
}: {
  spot: { top: string; left: string }
  seed: number
  reduced: boolean | null
  onPick: (s: string) => void
}) {
  const [tick, setTick] = useState(seed)
  const text = SAMPLES[tick % SAMPLES.length]

  // 错峰的爆裂重生节律:每个气泡周期不同,整体此起彼伏
  useEffect(() => {
    if (reduced) return
    const period = 4200 + (seed % 4) * 950 + (seed % 2) * 500
    const id = window.setInterval(() => setTick((t) => t + 1), period)
    return () => window.clearInterval(id)
  }, [reduced, seed])

  const drift = 12 + (seed % 3) * 7
  return (
    <motion.div
      className="absolute -translate-x-1/2 -translate-y-1/2"
      style={{ top: spot.top, left: spot.left }}
      animate={reduced ? undefined : { x: [0, drift, 0, -drift, 0], y: [0, -drift, drift * 0.7, drift, 0] }}
      transition={reduced ? undefined : { duration: 15 + (seed % 5) * 2, repeat: Infinity, ease: 'easeInOut' }}
    >
      <AnimatePresence mode="wait">
        <motion.button
          key={text}
          type="button"
          onClick={() => onPick(text)}
          className="pointer-events-auto cursor-pointer select-none rounded-full px-3.5 py-2 font-mono text-[11.5px] leading-none whitespace-nowrap"
          style={{
            color: 'rgba(255,255,255,.55)',
            background: 'rgba(255,255,255,.04)',
            border: '1px solid rgba(255,255,255,.1)',
            backdropFilter: 'blur(2px)',
          }}
          initial={reduced ? { opacity: 0.5, scale: 1 } : { opacity: 0, scale: 0.35 }}
          animate={reduced ? { opacity: 0.5, scale: 1 } : { opacity: 0.6, scale: 1 }}
          exit={reduced ? { opacity: 0 } : { opacity: 0, scale: 1.55, filter: 'blur(3px)' }}
          transition={{ duration: reduced ? 0.3 : 0.62, ease: [0.16, 1, 0.3, 1] }}
          whileHover={{ opacity: 0.96, color: '#fff', borderColor: 'rgba(79,179,158,.55)', scale: 1.06 }}
        >
          {text}
        </motion.button>
      </AnimatePresence>
    </motion.div>
  )
}

/** 阶段0:输入框四周环绕漂移 + 爆裂重生的需求示例气泡群。 */
function FloatingBubbles({
  reduced,
  onPick,
}: {
  reduced: boolean | null
  onPick: (s: string) => void
}) {
  return (
    <div className="pointer-events-none absolute inset-0 overflow-hidden">
      {BUBBLE_SPOTS.map((spot, i) => (
        <OrbitBubble key={i} spot={spot} seed={i} reduced={reduced} onPick={onPick} />
      ))}
    </div>
  )
}

/** 碎纸 / 清洗阶段:字符精确散裂归位;清洗时停用词字符灰化湮灭。 */
function ShredField({ shards, phase }: { shards: Shard[]; phase: Phase }) {
  const cleaning = phase === 'clean' || phase === 'reveal' || phase === 'web'
  return (
    <div className="relative flex min-h-[180px] flex-wrap items-center justify-center gap-x-1.5 gap-y-3 px-4">
      {shards.map((sh, i) => {
        const dropStop = cleaning && sh.isStop
        // token 之间用左 margin 拉开间隙(每个 token 首字符)
        const isTokenHead = i === 0 || shards[i - 1].tokenIndex !== sh.tokenIndex
        const ml = isTokenHead && i !== 0 ? 10 : 0
        return (
          <motion.span
            key={`${sh.token}-${i}`}
            className="font-disp font-semibold leading-none tracking-tight"
            style={{
              marginLeft: ml,
              fontSize: 'clamp(22px,3.6vw,34px)',
              letterSpacing: '-0.01em',
              color: dropStop ? 'var(--color-faint)' : '#fff',
            }}
            initial={{ opacity: 0, x: sh.dx, y: sh.dy, rotate: sh.rot, scale: 0.8 }}
            animate={
              dropStop
                ? { opacity: 0, x: 0, y: 22, rotate: 0, scale: 0.7, filter: 'blur(2px)' }
                : { opacity: 1, x: 0, y: 0, rotate: 0, scale: 1, filter: 'blur(0px)' }
            }
            transition={{
              duration: dropStop ? 0.45 : 0.55,
              ease: [0.16, 1, 0.3, 1],
              delay: dropStop ? (sh.tokenIndex % 6) * 0.04 : i * 0.025,
            }}
          >
            {sh.char}
          </motion.span>
        )
      })}
    </div>
  )
}

/** 单个网状图节点(绝对定位,圈坐标)。fontSize + ring color + instant 支持。 */
function NodeChip({ node, x, y, originX, originY, fontSize, dimmed, active, delay, reduced, instant, tint, onEnter, onLeave }: {
  node: GraphNode; x: number; y: number; originX: number; originY: number; fontSize: number
  dimmed: boolean; active: boolean; delay: number; reduced: boolean | null; instant: boolean
  tint?: string; onEnter: () => void; onLeave: () => void
}) {
  const isRoot = node.kind === 'root'
  const isBlind = node.kind === 'blind'
  const isRegion = node.groupKind === 'region' && !!tint

  // 各类观感(几何不变:padding px-3.5 / min-h-44 / 字号 fontSize / 盲点圆点 全保留)
  let bg: string, border: string, color: string, weight: number
  if (isRoot) {
    bg = isRegion ? (tint as string) : 'linear-gradient(135deg, var(--color-brandh), var(--color-brand))'
    border = `1px solid ${isRegion ? (tint as string) : 'var(--border-brand-hi)'}`
    color = 'rgba(6,18,15,.95)'; weight = 700
  } else if (isBlind) {
    bg = 'rgba(180,121,31,.10)'; border = '1px solid rgba(180,121,31,.42)'; color = '#D4A855'; weight = 500
  } else if (isRegion) {
    bg = 'var(--surface-2)'; border = `1.5px solid ${tint}`; color = 'var(--text-primary)'; weight = 500
  } else {
    bg = 'var(--surface-2)'; border = '1px solid var(--border-default)'; color = 'var(--text-primary)'; weight = 500
  }

  // 辉光:root/word/region 由 active(hover/focus)驱动;blind 用 CSS .blind-pulse 呼吸,motion 不接管其 boxShadow。
  let idleGlow: string | undefined
  let activeGlow: string | undefined
  if (isRoot && !isRegion) { idleGlow = 'var(--glow-root)'; activeGlow = 'var(--glow-root-hover)' }
  else if (isRoot && isRegion) { idleGlow = `0 0 0 1px ${tint}, var(--shadow-2)`; activeGlow = `0 0 0 1px ${tint}, 0 0 16px 3px rgba(6,18,15,.6)` }
  else if (isRegion) { idleGlow = '0 2px 8px rgba(6,18,15,.55)'; activeGlow = `0 0 0 1px ${tint}, 0 0 14px 2px rgba(6,18,15,.6)` }
  else if (!isBlind) { idleGlow = 'var(--shadow-1)'; activeGlow = 'var(--glow-node-hover)' }
  // isBlind: idleGlow/activeGlow 保持 undefined → CSS .blind-pulse 控制

  const launchX = isRoot ? 0 : originX - x
  const launchY = isRoot ? 0 : originY - y
  return (
    <motion.button
      type="button"
      onMouseEnter={onEnter} onMouseLeave={onLeave} onFocus={onEnter} onBlur={onLeave}
      className={`absolute z-10 inline-flex min-h-[44px] -translate-x-1/2 -translate-y-1/2 cursor-pointer items-center gap-1.5 rounded-full px-3.5 leading-none whitespace-nowrap${isBlind ? ' blind-pulse' : ''}`}
      style={{ left: x, top: y, fontSize, fontFamily: isBlind ? 'var(--font-mono)' : 'var(--font-sans)', fontWeight: weight, background: bg, border, color,
        transition: reduced ? undefined : 'left 0.45s cubic-bezier(0.22,1,0.36,1), top 0.45s cubic-bezier(0.22,1,0.36,1)' }}
      initial={reduced || instant ? { opacity: 1, scale: 1, x: 0, y: 0 } : { opacity: 0, scale: 0.4, x: launchX, y: launchY }}
      animate={{ opacity: dimmed ? 0.16 : 1, scale: active ? 1.08 : 1, x: 0, y: 0,
        ...(isBlind ? {} : { boxShadow: active ? (activeGlow as string) : (idleGlow as string) }) }}
      transition={reduced || instant ? { duration: 0 } : { duration: 0.6, ease: [0.16, 1, 0.3, 1], delay, opacity: { duration: 0.4, delay } }}
    >
      {isBlind && <span className="inline-block h-1.5 w-1.5 shrink-0 rounded-full" style={{ background: '#B4791F', boxShadow: '0 0 4px rgba(180,121,31,.55)' }} aria-hidden />}
      {node.label}
    </motion.button>
  )
}

function RegionPicker({ sentence, suggestions, onConfirm, onCancel }: {
  sentence: string; suggestions: string[]; onConfirm: (regions: string[]) => void; onCancel: () => void
}) {
  const [picked, setPicked] = useState<string[]>([])
  const [val, setVal] = useState('')
  const toggle = (s: string) => setPicked((p) => (p.includes(s) ? p.filter((x) => x !== s) : [...p, s]))
  const addCustom = () => {
    const t = val.trim()
    if (t && !picked.includes(t)) setPicked((p) => [...p, t])
    setVal('')
  }
  const options = [...new Set([...suggestions, ...picked])]   // 候选 ∪ 已自定义,统一可切换
  return (
    <div className="absolute inset-0 z-50 flex items-center justify-center px-6" style={{ background: 'rgba(6,10,16,.72)', backdropFilter: 'blur(4px)' }}>
      <div className="w-full max-w-[440px] rounded-2xl p-6" style={{ background: '#0E1420', border: '1px solid rgba(255,255,255,.14)' }}>
        <div className="mb-1 font-mono text-[11px] tracking-[0.16em] text-brandd">● 这条需求没说目标市场</div>
        <div className="mb-4 text-[14px]" style={{ color: 'rgba(255,255,255,.6)' }}>「{sentence}」要卖到哪些市场?<span className="text-brandd">可多选</span>。</div>
        <div className="mb-3 flex flex-wrap gap-2">
          {options.map((s) => {
            const on = picked.includes(s)
            return (
              <button key={s} type="button" onClick={() => toggle(s)} className="cursor-pointer rounded-full px-3.5 py-2 text-[13px]"
                style={{ background: on ? 'var(--color-brand)' : 'rgba(79,179,158,.14)', border: `1px solid ${on ? 'var(--color-brand)' : 'rgba(79,179,158,.5)'}`, color: '#fff' }}>
                {on ? '✓ ' : ''}{s}
              </button>
            )
          })}
        </div>
        <form onSubmit={(e) => { e.preventDefault(); addCustom() }} className="mb-4 flex items-center gap-2">
          <input value={val} onChange={(e) => setVal(e.target.value)} placeholder="自定义并添加目标国家/地区…"
            className="min-w-0 flex-1 rounded-full px-4 py-2.5 text-[14px] outline-none"
            style={{ background: 'rgba(255,255,255,.06)', border: '1px solid rgba(255,255,255,.16)', color: '#fff' }} />
          <button type="submit" disabled={!val.trim()} className="shrink-0 rounded-full px-4 py-2.5 text-[14px] font-medium disabled:opacity-40"
            style={{ background: 'rgba(255,255,255,.1)', color: '#fff' }}>添加</button>
        </form>
        <div className="flex items-center gap-3">
          <button type="button" disabled={!picked.length} onClick={() => onConfirm(picked)}
            className="rounded-full px-5 py-2.5 text-[14px] font-medium cursor-pointer disabled:opacity-40"
            style={{ background: 'var(--color-brand)', color: '#fff' }}>
            确定{picked.length ? `(${picked.length})` : ''}
          </button>
          <button type="button" onClick={onCancel} className="text-[12px] cursor-pointer" style={{ color: 'rgba(255,255,255,.45)' }}>取消</button>
        </div>
      </div>
    </div>
  )
}

/* -------------------------------------------------------------------- 主组件 */

export function CustomizePage() {
  const [sp] = useSearchParams()
  const nav = useNavigate()
  const reduced = useReducedMotion()

  const email = sp.get('email') || (typeof window !== 'undefined' ? window.localStorage.getItem('intelEmail') || '' : '')
  useEffect(() => { if (!email) nav('/login') }, [email, nav])

  const [kw, setKw] = useState('')
  const [phase, setPhase] = useState<Phase>('idle')
  const [revealRing, setRevealRing] = useState(0)
  const [sentences, setSentences] = useState<string[]>([])
  const cacheRef = useRef<Map<string, AIData>>(new Map())
  const [cacheVer, setCacheVer] = useState(0)
  const [adding, setAdding] = useState<string | null>(null)
  const prevIdsRef = useRef<Set<string>>(new Set())
  const resolvingRef = useRef(false)
  const [busy, setBusy] = useState(false)
  const [pending, setPending] = useState<{ sentence: string; suggestions: string[] } | null>(null)

  const [focus, setFocus] = useState<string | null>(null)
  const stageRef = useRef<HTMLDivElement | null>(null)
  const viewportRef = useRef<HTMLDivElement | null>(null)
  const [view, setView] = useState({ zoom: 1, tx: 0, ty: 0 })   // 画布缩放/平移(纯视觉,不影响零重叠坐标)
  const [smooth, setSmooth] = useState(false)                    // 仅按钮缩放/适应时给 transform 加过渡;平移/滚轮即时
  const panRef = useRef({ active: false, sx: 0, sy: 0, tx: 0, ty: 0 })
  const timers = useRef<number[]>([])
  const clearTimers = useCallback(() => { timers.current.forEach((t) => window.clearTimeout(t)); timers.current = [] }, [])
  useEffect(() => () => clearTimers(), [clearTimers])

  /* 邮箱回填:拉取已有句子并重建缓存 */
  useEffect(() => {
    if (!email) return
    let alive = true
    fetchRequirements(email)
      .then(async (r) => {
        if (!alive || !r.exists || !r.sentences.length) return
        // 已存句子本就 region-explicit(补全时已写进地区);回填时解析出全部已明确地区、逐个分析合并,绝不让 analyze 猜。
        await Promise.all(r.sentences.map(async (s) => {
          try {
            const res = await fetchResolveRegion(s, [])
            const rs = res.regions.length ? res.regions : ['']
            const datas = await Promise.all(rs.map((rg) => fetchAnalyze(s, rg)))
            cacheRef.current.set(s, mergeAnalyses(datas))
          } catch { cacheRef.current.set(s, presetToAIData(cleanRoots(segment(s)))) }
        }))
        if (!alive) return
        setSentences(r.sentences)
        setCacheVer((v) => v + 1)
        setRevealRing(99)
        setPhase('web')
      })
      .catch(() => {})
    return () => { alive = false }
  }, [email])

  /* 合并所有句子的图 */
  const graph = useMemo<Graph | null>(() => {
    void cacheVer
    const datas = sentences.map((s) => cacheRef.current.get(s)).filter(Boolean) as AIData[]
    if (!datas.length) return null
    return buildGraph(mergeAnalyses(datas))
  }, [sentences, cacheVer])

  const markets = useMemo(() => (graph ? marketsOf(graph) : []), [graph])

  /* 用确定的(句子, 地区集)跑分析。流式:LLM 边生成边按行推,前端逐节点增量长出
     (出现由数据到达驱动,revealRing 恒 99,不再定时假发射)。多市场=逐 region 串行流式合并。 */
  const runAnalyze = useCallback((sentence: string, regions: string[]) => {
    clearTimers()
    setAdding(sentence); setRevealRing(99)
    const rs = regions.length ? regions : ['']
    const done: AIData[] = []
    const commit = (partial: AIData | null) => {
      const all = (partial ? [...done, partial] : [...done]).filter(Boolean) as AIData[]
      if (!all.length) return
      cacheRef.current.set(sentence, mergeAnalyses(all))
      setSentences((prev) => (prev.includes(sentence) ? prev : [...prev, sentence]))
      setCacheVer((x) => x + 1)
    }

    // reduced-motion:阻塞分析直接成图,不做流式
    if (reduced) {
      setPhase('clean')
      ;(async () => {
        for (const rg of rs) {
          try { done.push(await fetchAnalyze(sentence, rg)) }
          catch { done.push(presetToAIData(cleanRoots(segment(sentence)))) }
        }
        commit(null); setAdding(null); setPhase('web')
      })()
      return
    }

    // 流式:碎纸短动画 → 逐 region 流式逐节点长出
    setPhase('shred')
    timers.current.push(window.setTimeout(() => setPhase('clean'), 600))
    ;(async () => {
      for (const rg of rs) {
        try {
          const finalD = await streamAnalyze(sentence, rg, (partial) => { clearTimers(); setPhase('reveal'); commit(partial) })
          done.push(finalD)
        } catch {
          try { done.push(await fetchAnalyze(sentence, rg)) }
          catch { done.push(presetToAIData(cleanRoots(segment(sentence)))) }
        }
        commit(null)
      }
      setAdding(null); setRevealRing(99); setPhase('web')
    })()
  }, [reduced, clearTimers])

  /* 新增一句需求:先解析地区 */
  const addSentence = useCallback(async (raw: string) => {
    const v = raw.trim()
    if (!v || sentences.includes(v) || resolvingRef.current) return
    resolvingRef.current = true
    try {
      prevIdsRef.current = new Set((graph?.nodes || []).map((n) => n.id))
      setKw('')
      const knownMarkets = markets
      let res: ResolveResult
      try { res = await fetchResolveRegion(v, knownMarkets) }
      catch { res = { regions: [], source: 'needs_completion', suggestions: knownMarkets, countryCodes: [] } }
      if (res.source === 'explicit' && res.regions.length) {
        runAnalyze(v, res.regions)
      } else {
        setPending({ sentence: v, suggestions: res.suggestions.length ? res.suggestions : knownMarkets })
      }
    } finally {
      resolvingRef.current = false
    }
  }, [sentences, graph, markets, runAnalyze])

  /* picker 确定(可多个市场):AI 把全部市场写进句子 → 逐市场分析合并 */
  const confirmRegions = useCallback(async (regions: string[]) => {
    const p = pending
    if (!p || !regions.length) return
    setPending(null)
    const joined = regions.join('、')
    let sentence = p.sentence
    try { sentence = await fetchRewrite(p.sentence, joined) } catch { sentence = `${p.sentence}(目标市场:${joined})` }
    runAnalyze(sentence, regions)
  }, [pending, runAnalyze])

  /* 删除一句需求 */
  const deleteSentence = useCallback((s: string) => {
    cacheRef.current.delete(s)
    setSentences((prev) => prev.filter((x) => x !== s))
    setCacheVer((x) => x + 1)
    prevIdsRef.current = new Set()
    setRevealRing(99)
  }, [])

  /* 保存并跳转 Dashboard */
  const save = useCallback(async () => {
    if (!email || !sentences.length || busy) return
    setBusy(true)
    try { await subscribe(email, sentences, markets) } catch { /* 失败也进 dashboard */ }
    nav('/dashboard?email=' + encodeURIComponent(email))
  }, [email, sentences, busy, nav, markets])

  /* 碎纸阶段拆分 token */
  const tokens = useMemo(() => (adding ? segment(adding) : []), [adding])
  const shards = useMemo(() => (tokens.length ? buildShards(tokens) : []), [tokens])

  /* 像素布局(零重叠;画布尺寸由布局自身反推,不依赖容器测量 → 无反馈环) */
  const layout = useMemo(() => (graph ? layoutGraph(graph) : { nodes: [] as PlacedNode[], width: 640, height: 640 }), [graph])
  const placed = layout.nodes
  const stageW = layout.width
  const stageH = layout.height
  const posById = useMemo(() => { const m = new Map<string, { x: number; y: number }>(); placed.forEach((p) => m.set(p.node.id, { x: p.x, y: p.y })); return m }, [placed])

  /* ---- 画布缩放 / 平移(视觉变换,坐标系不变 → 零重叠不受影响)---- */
  const fitScaleRef = useRef(0.05)   // 当前"完全显示"的缩放比例 = 缩小下限
  const fitView = useCallback((animated = false) => {
    const vp = viewportRef.current
    if (!vp || !vp.clientWidth || !vp.clientHeight) return
    const z = Math.min(1, Math.max(0.05, Math.min(vp.clientWidth / stageW, vp.clientHeight / stageH) * 0.94))
    fitScaleRef.current = z
    setSmooth(animated)
    setView({ zoom: z, tx: (vp.clientWidth - stageW * z) / 2, ty: (vp.clientHeight - stageH * z) / 2 })
  }, [stageW, stageH])
  const reset100 = useCallback(() => {
    const vp = viewportRef.current
    const vw = vp ? vp.clientWidth : 0
    const vh = vp ? vp.clientHeight : 0
    setSmooth(true)
    setView({ zoom: 1, tx: (vw - stageW) / 2, ty: (vh - stageH) / 2 })
  }, [stageW, stageH])
  const zoomAround = useCallback((factor: number, ax: number, ay: number, animated = false) => {
    setSmooth(animated)
    setView((v) => {
      const z = Math.max(fitScaleRef.current, v.zoom * factor)   // 下限=完全显示比例;放大暂不设上限
      const k = z / v.zoom
      return { zoom: z, tx: ax - k * (ax - v.tx), ty: ay - k * (ay - v.ty) }
    })
  }, [])
  const zoomBtn = useCallback((factor: number) => {
    const vp = viewportRef.current
    zoomAround(factor, vp ? vp.clientWidth / 2 : 0, vp ? vp.clientHeight / 2 : 0, true)
  }, [zoomAround])
  // 始终持有最新 fitView(供回调 ref 里的 RO 调用,避免 stale 闭包)
  const fitViewRef = useRef(fitView)
  fitViewRef.current = fitView
  const vpCleanup = useRef<(() => void) | null>(null)
  // 回调 ref:视口【真正挂载那一刻】(无论 AnimatePresence 延迟多久)装上 RO(自动适应)+ 滚轮缩放;卸载即清理。
  // RO 开始观察即回调一次 → 首次自动适应;窗口尺寸变化也重适应。fitView 只改 transform 不改视口尺寸 → 无回环。
  const setViewportRef = useCallback((el: HTMLDivElement | null) => {
    vpCleanup.current?.()
    vpCleanup.current = null
    viewportRef.current = el
    if (!el || typeof ResizeObserver === 'undefined') return
    const ro = new ResizeObserver(() => fitViewRef.current())
    ro.observe(el)
    const onWheel = (e: WheelEvent) => {
      e.preventDefault()
      const r = el.getBoundingClientRect()
      zoomAround(e.deltaY < 0 ? 1.12 : 0.89, e.clientX - r.left, e.clientY - r.top, true)
    }
    el.addEventListener('wheel', onWheel, { passive: false })
    vpCleanup.current = () => { ro.disconnect(); el.removeEventListener('wheel', onWheel) }
  }, [zoomAround])
  // 增删句(图尺寸变化)且视口已挂载时重适应
  // 画布尺寸变(增删句 / 流式生长)→ 带过渡地重适应,使缩放随雷达生长平滑变化
  useEffect(() => { fitViewRef.current(true) }, [stageW, stageH])
  // 流式/回填完成(进入 web)→ 强制重适应一次,纠正多区流式期间可能残留的异常缩放,保证终态必为"完全显示"
  useEffect(() => { if (phase === 'web') fitViewRef.current(true) }, [phase])
  const onPanDown = (e: ReactPointerEvent) => {
    if ((e.target as HTMLElement).closest('button')) return   // 点节点/按钮不触发平移
    setSmooth(false)                                          // 平移即时跟手,不要过渡
    panRef.current = { active: true, sx: e.clientX, sy: e.clientY, tx: view.tx, ty: view.ty }
    ;(e.currentTarget as HTMLElement).setPointerCapture?.(e.pointerId)
  }
  const onPanMove = (e: ReactPointerEvent) => {
    if (!panRef.current.active) return
    const p = panRef.current
    setView((v) => ({ ...v, tx: p.tx + (e.clientX - p.sx), ty: p.ty + (e.clientY - p.sy) }))
  }
  const onPanUp = (e: ReactPointerEvent) => {
    panRef.current.active = false
    ;(e.currentTarget as HTMLElement).releasePointerCapture?.(e.pointerId)
  }
  // 当前可见节点(逐圈 reveal 门控):旧节点恒显;新节点需 ring<=revealRing。边须两端皆可见才画。
  const visibleIds = useMemo(() => {
    const s = new Set<string>()
    placed.forEach((p) => { if (prevIdsRef.current.has(p.node.id) || p.node.ring <= revealRing) s.add(p.node.id) })
    return s
  }, [placed, revealRing])

  /* hover 邻居高亮 */
  const neighborIds = useMemo(() => {
    if (!focus || !graph) return null
    const set = new Set<string>([focus])
    graph.edges.forEach((e) => { if (e.from === focus) set.add(e.to); if (e.to === focus) set.add(e.from) })
    return set
  }, [focus, graph])

  /* 当前步骤序号(步骤条三态判定) */
  const curStep = PHASE_ORDER.indexOf(phase)

  /* 叙事块分组:idle / shred·clean / graph */
  const block: 'idle' | 'shred' | 'graph' =
    phase === 'idle'
      ? 'idle'
      : phase === 'shred' || phase === 'clean'
        ? 'shred'
        : 'graph'

  /* 过渡时间(reduced 时瞬时) */
  const crossfade = reduced
    ? { duration: 0 }
    : { duration: 0.55, ease: [0.16, 1, 0.3, 1] as const }

  /* 几何常量(用于 SVG 参考圆/准星);坐标系与 layoutGraph 一致(圆心 = 画布中心) */
  const cx = stageW / 2
  const cy = stageH / 2
  const radius = Math.max(120, stageW / 2 - 28)

  /* ---------------------------------------------------------------- 渲染 */
  // 登录前置:未登录不渲染分析页(useEffect 已重定向到 /login),避免闪一帧
  if (!email) return null
  return (
    <div
      className="flex h-[100dvh] flex-col overflow-hidden"
      style={{
        color: 'var(--text-primary)',
        background:
          'var(--surface-0) radial-gradient(ellipse 75% 45% at 50% -5%, rgba(23,107,92,.07) 0%, transparent 65%) no-repeat',
      }}
    >
      <Header />

      <main className="relative flex min-h-0 flex-1 flex-col overflow-hidden">
        {/* 顶部步骤条(情报终端进度面包屑) */}
        <div
          className="relative w-full overflow-hidden"
          style={{ background: 'rgba(11,26,23,.80)', borderBottom: '1px solid rgba(23,107,92,.10)' }}
        >
          <div className="mx-auto flex w-full max-w-[1120px] items-center gap-1.5 px-6 py-3">
            {PHASE_ORDER.map((p, i) => {
              const state = i === curStep ? 'cur' : i < curStep ? 'done' : 'todo'
              const dotColor = state === 'todo' ? 'var(--color-muted)' : 'var(--color-brandd)'
              const dotOpacity = state === 'cur' ? 1 : state === 'done' ? 0.65 : 0.45
              const txtColor =
                state === 'cur' ? 'var(--text-primary)' : state === 'done' ? 'var(--color-brandd)' : 'var(--text-tertiary)'
              return (
                <span key={p} className="flex items-center gap-1.5">
                  {i > 0 && (
                    <span className="select-none font-mono text-[10px]" style={{ color: 'var(--text-tertiary)' }}>
                      ›
                    </span>
                  )}
                  <span className="flex items-center gap-1.5">
                    <span
                      className={`h-1.5 w-1.5 shrink-0 rounded-full${state === 'cur' ? ' step-pulse' : ''}`}
                      style={{ background: dotColor, opacity: dotOpacity }}
                    />
                    <span
                      className="font-mono text-[11px] tracking-[0.08em] transition-colors duration-300"
                      style={{ color: txtColor }}
                    >
                      {STEP_SHORT[p]}
                    </span>
                  </span>
                </span>
              )
            })}
            {graph && (
              <span className="ml-auto font-mono text-[10px] tracking-[0.04em]" style={{ color: 'var(--text-tertiary)' }}>
                {graph.nodes.length} 节点{markets.length ? ` · ${markets.length} 市场` : ''}
              </span>
            )}
          </div>
          {/* 底部进度轨道 */}
          <div
            className="pointer-events-none absolute bottom-0 left-0 h-0.5"
            style={{
              width: `${PROGRESS_PCT[phase]}%`,
              background: 'linear-gradient(90deg, var(--color-brand) 0%, var(--color-brandd) 60%, rgba(79,179,158,0) 100%)',
              transition: 'width .6s cubic-bezier(.16,1,.3,1)',
            }}
          />
        </div>

        {/* ============ 三大叙事块统一交叉淡入淡出 ============ */}
        <AnimatePresence mode="wait" initial={false}>
          {/* ===================== 阶段0 待输入 ===================== */}
          {block === 'idle' && (
            <motion.section
              key="block-idle"
              className="relative flex flex-1 items-center justify-center px-6"
              initial={reduced ? false : { opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={reduced ? { opacity: 0 } : { opacity: 0, filter: 'blur(2px)' }}
              transition={crossfade}
            >
              <FloatingBubbles reduced={reduced} onPick={(s) => setKw(s)} />

              <div className="relative z-10 w-full max-w-[680px] text-center">
                <div className="mb-4 font-mono text-[12px] tracking-[0.16em] text-brandd">
                  ● 把一句话需求,织成关键词情报雷达
                </div>
                <h1
                  className="mb-3 font-disp font-semibold tracking-tight"
                  style={{ fontSize: 'clamp(30px,5vw,52px)', lineHeight: 1.08, letterSpacing: '-0.02em' }}
                >
                  说出你想做的外贸生意
                </h1>
                <p className="mb-9 text-[15px]" style={{ color: 'rgba(255,255,255,.58)' }}>
                  拆解 → 清洗 → 圈层扩展 → 成网。点四周示例,或自己写一句。
                </p>

                <form onSubmit={(e) => { e.preventDefault(); addSentence(kw) }} className="relative mx-auto flex items-center gap-2">
                  <div className="intel-field-hero flex min-h-[56px] flex-1 items-center gap-2.5 rounded-full px-5">
                    <span className="select-none font-mono text-[13px] text-brandd" aria-hidden>
                      &gt;_
                    </span>
                    <input
                      autoFocus
                      value={kw}
                      onChange={(e) => setKw(e.target.value)}
                      placeholder={SAMPLES[0]}
                      aria-label="输入你的外贸需求"
                      className="min-w-0 flex-1 bg-transparent text-[16px] outline-none placeholder:text-[rgba(255,255,255,.34)] sm:text-[17px]"
                      style={{ color: 'var(--text-primary)', caretColor: 'var(--color-brandd)' }}
                    />
                  </div>
                  <AnimatePresence>
                    {kw.trim() && (
                      <motion.button
                        type="submit"
                        aria-label="确认,开始拆解"
                        className="flex h-[56px] w-[56px] shrink-0 cursor-pointer items-center justify-center rounded-full"
                        style={{ background: 'linear-gradient(160deg, var(--color-brandh), var(--color-brand))', color: 'rgba(6,18,15,.95)', boxShadow: 'var(--glow-brand-btn)' }}
                        initial={{ opacity: 0, scale: 0.6, width: 0 }}
                        animate={{ opacity: 1, scale: 1, width: 56 }}
                        exit={{ opacity: 0, scale: 0.6, width: 0 }}
                        transition={{ duration: 0.3, ease: [0.16, 1, 0.3, 1] }}
                        whileHover={{ y: -1 }}
                        whileTap={{ y: 1 }}
                      >
                        <ArrowRight size={20} weight="bold" />
                      </motion.button>
                    )}
                  </AnimatePresence>
                </form>

                <p className="mt-5 font-mono text-[11.5px]" style={{ color: 'rgba(255,255,255,.32)' }}>
                  点四周的示例气泡可直接填入
                </p>
              </div>
              {pending && (
                <RegionPicker sentence={pending.sentence} suggestions={pending.suggestions}
                  onConfirm={confirmRegions} onCancel={() => setPending(null)} />
              )}
            </motion.section>
          )}

          {/* ===================== 阶段1-2 碎纸 / 清洗 ===================== */}
          {block === 'shred' && (
            <motion.section
              key="block-shred"
              className="flex flex-1 flex-col items-center justify-center px-6"
              initial={reduced ? false : { opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={reduced ? { opacity: 0 } : { opacity: 0, scale: 0.985, filter: 'blur(3px)' }}
              transition={crossfade}
            >
              <div className="mb-8 text-center">
                <div
                  className="mb-2 font-mono text-[11px] tracking-[0.2em]"
                  style={{ color: 'rgba(255,255,255,.4)' }}
                >
                  {phase === 'shred' ? 'PROC · 分词散裂' : 'PROC · 清洗停用词'}
                </div>
                <p className="text-[14px]" style={{ color: 'rgba(255,255,255,.55)' }}>
                  {phase === 'shred'
                    ? '把整句精确拆成一个个字符 / 词块'
                    : '去掉「我 / 想 / 做 / 的…」,留下有效关键词'}
                </p>
              </div>
              <ShredField shards={shards} phase={phase} />
              {phase === 'clean' && adding && (
                <div className="mt-8 flex items-center gap-2 font-mono text-[12px]" style={{ color: 'rgba(255,255,255,.5)' }}>
                  <span className="h-1.5 w-1.5 rounded-full bg-brandd pulse-dot" />
                  AI 正在推演关键词网络…
                </div>
              )}
            </motion.section>
          )}

          {/* ===================== 阶段3-4 网状图(发射 → 成网) ===================== */}
          {block === 'graph' && (
            <motion.section
              key="block-graph"
              className="flex min-h-0 flex-1 flex-row gap-3 overflow-hidden px-4 pb-3"
              initial={reduced ? false : { opacity: 0, filter: 'blur(3px)' }}
              animate={{ opacity: 1, filter: 'blur(0px)' }}
              exit={reduced ? { opacity: 0 } : { opacity: 0 }}
              transition={crossfade}
            >
              {/* 左栏:独立浮起面板(需求列表 + 操作;列表过多则自身滚动) */}
              <aside className="flex w-[300px] shrink-0 flex-col gap-3 overflow-hidden rounded-[14px] p-4"
                style={{ background: 'var(--surface-1)', border: '1px solid var(--border-default)', boxShadow: 'var(--shadow-2)' }}>
                <div className="flex items-center gap-2">
                  <span className="font-disp text-[17px] font-semibold tracking-tight" style={{ color: 'var(--text-primary)' }}>我的需求</span>
                  <span className="inline-flex items-center rounded-full px-2 py-0.5 font-mono text-[10px] font-medium"
                    style={{ background: 'rgba(23,107,92,.18)', border: '1px solid var(--border-brand)', color: 'var(--color-brandd)' }}>
                    {sentences.length} 条
                  </span>
                </div>
                <div className="flex min-h-0 flex-1 flex-col gap-2 overflow-y-auto pr-1">
                  {sentences.map((s) => (
                    <motion.div key={s} className="group relative shrink-0 overflow-hidden rounded-[10px] py-3 pl-4 pr-9"
                      style={{ background: 'var(--surface-2)', border: '1px solid var(--border-default)', boxShadow: 'var(--shadow-1), inset 0 1px 0 var(--border-inset)' }}
                      initial={reduced ? false : { opacity: 0, x: -10 }} animate={{ opacity: 1, x: 0 }}
                      transition={{ duration: 0.32, ease: [0.25, 0.46, 0.45, 0.94] }}>
                      <span className="pointer-events-none absolute bottom-[12%] left-0 top-[12%] w-0.5 rounded-r" aria-hidden
                        style={{ background: 'linear-gradient(180deg, transparent, var(--color-brandd) 28%, var(--color-brandd) 72%, transparent)', opacity: 0.65 }} />
                      <span className="block text-[13px] leading-relaxed" style={{ color: 'var(--text-primary)' }}>{s}</span>
                      <button type="button" onClick={() => deleteSentence(s)} aria-label="删除这条需求"
                        className="del-btn absolute right-2 top-2 flex h-7 w-7 items-center justify-center rounded-[6px] cursor-pointer opacity-50 group-hover:opacity-100">
                        <X size={14} weight="bold" />
                      </button>
                    </motion.div>
                  ))}
                </div>
                <form onSubmit={(e) => { e.preventDefault(); addSentence(kw) }} className="flex items-center gap-2">
                  <input value={kw} onChange={(e) => setKw(e.target.value)} placeholder="再加一句需求…"
                    className="intel-field min-w-0 flex-1 rounded-full px-4 py-2.5 text-[14px] outline-none"
                    style={{ color: 'var(--text-primary)', caretColor: 'var(--color-brandd)' }} />
                  <button type="submit" disabled={!kw.trim()} aria-label="添加"
                    className="flex h-10 w-10 shrink-0 cursor-pointer items-center justify-center rounded-full text-[18px] leading-none transition-transform hover:-translate-y-px active:translate-y-0 disabled:opacity-40"
                    style={{ background: 'linear-gradient(160deg, var(--color-brandh), var(--color-brand))', color: 'rgba(6,18,15,.95)', boxShadow: 'var(--glow-brand-btn)' }}>＋</button>
                </form>
                <div className="rounded-[10px] p-3" style={{ background: 'var(--surface-2)', border: '1px solid var(--border-subtle)' }}>
                  <div className="mb-2 font-mono text-[10px] uppercase tracking-[0.16em]" style={{ color: 'var(--text-tertiary)' }}>节点图例</div>
                  <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 text-[11px]" style={{ color: 'var(--text-secondary)' }}>
                    <span className="flex items-center gap-1.5"><span className="h-2 w-2 rounded-full" style={{ background: 'var(--color-brandd)', boxShadow: '0 0 5px rgba(79,179,158,.45)' }} /> 产品根</span>
                    <span className="flex items-center gap-1.5"><span className="h-2 w-2 rounded-full" style={{ border: '1.5px solid rgba(245,245,247,.45)' }} /> 扩展</span>
                    <span className="flex items-center gap-1.5"><span className="h-2 w-2 rounded-full" style={{ background: 'rgba(180,121,31,.25)', border: '1.5px solid var(--color-amber)', boxShadow: '0 0 4px rgba(180,121,31,.35)' }} /> 盲点</span>
                    {markets.map((m) => (
                      <span key={m} className="flex items-center gap-1.5"><span className="h-2 w-2 rounded-full" style={{ background: marketColor(m, markets) }} /> {m}</span>
                    ))}
                  </div>
                </div>
                <div className="flex flex-col gap-2">
                  <button type="button" onClick={save} disabled={busy || !sentences.length}
                    className="inline-flex min-h-[44px] cursor-pointer items-center justify-center gap-2 rounded-[10px] px-5 text-[14px] font-semibold transition-all hover:-translate-y-px active:translate-y-0 disabled:opacity-40"
                    style={{ background: 'linear-gradient(160deg, var(--color-brandh), var(--color-brand))', border: '1px solid rgba(79,179,158,.30)', color: 'rgba(6,18,15,.95)', boxShadow: 'var(--glow-brand-btn)' }}>
                    <FloppyDisk size={17} weight="bold" />
                    {busy ? '保存中…' : '保存我的雷达 →'}
                  </button>
                  <button type="button"
                    onClick={() => { clearTimers(); setSentences([]); cacheRef.current.clear(); setCacheVer((v) => v + 1); prevIdsRef.current = new Set(); setRevealRing(0); setPhase('idle') }}
                    className="ghost-btn inline-flex min-h-[40px] cursor-pointer items-center justify-center gap-1.5 rounded-[10px] text-[14px] font-medium">
                    <ArrowCounterClockwise className="ghost-ico" size={14} weight="bold" style={{ color: 'var(--text-tertiary)' }} /> 重新开始
                  </button>
                </div>
              </aside>

              {/* 右栏:雷达(标题浮层 + 可缩放视口 + 控制条) */}
              <div className="relative min-h-0 flex-1">
                <div className="pointer-events-none absolute inset-x-0 top-2 z-10 text-center font-mono text-[10.5px] tracking-[0.18em]" style={{ color: 'var(--text-tertiary)' }}>
                  {phase === 'reveal' ? 'NET · 逐圈发射 · 生长中' : 'NET · 关键词情报网络'} · <span style={{ color: 'var(--color-brandd)' }}>绿根词</span> / 白扩展 / <span style={{ color: 'var(--color-amber)' }}>琥珀盲点</span>
                </div>
                {markets.length > 0 && (
                  <div className="pointer-events-none absolute inset-x-0 top-7 z-10 flex flex-wrap items-center justify-center gap-2 px-4">
                    {markets.map((m) => {
                      const c = marketColor(m, markets)
                      return (
                        <span key={m} className="rounded-full px-2.5 py-1 font-mono text-[10.5px]"
                          style={{ background: 'rgba(8,15,13,.72)', border: `1px solid ${c}`, color: 'var(--text-primary)', boxShadow: '0 2px 8px rgba(6,18,15,.45)' }}>
                          <span className="mr-1 inline-block h-2 w-2 rounded-full align-middle" style={{ background: c }} />{m}
                        </span>
                      )
                    })}
                  </div>
                )}

                {/* 可缩放/平移视口(填满右栏;沉入式深底 + 氛围层) */}
                <div
                  ref={setViewportRef}
                  className="absolute inset-0 overflow-hidden rounded-[14px]"
                  style={{
                    touchAction: 'none', cursor: 'grab',
                    background: 'var(--surface-radar)',
                    border: '1px solid var(--border-subtle)',
                    boxShadow: 'var(--shadow-3), inset 0 1px 0 var(--border-inset), inset 0 0 1px rgba(79,179,158,.06)',
                  }}
                  onPointerDown={onPanDown}
                  onPointerMove={onPanMove}
                  onPointerUp={onPanUp}
                  onPointerLeave={onPanUp}
                >
                {/* 氛围层(视口固定,不随平移;纯 CSS 背景,不含 filter) */}
                <div className="pointer-events-none absolute inset-0" aria-hidden
                  style={{ background: 'radial-gradient(ellipse 55% 55% at 50% 50%, rgba(23,107,92,.07) 0%, rgba(23,107,92,.03) 35%, transparent 65%)' }} />
                <div className="pointer-events-none absolute inset-0" aria-hidden
                  style={{ background: 'radial-gradient(ellipse 88% 88% at 50% 50%, transparent 38%, rgba(5,10,9,.60) 100%)' }} />
                <div className="pointer-events-none absolute left-1/2 top-0 h-px -translate-x-1/2" aria-hidden
                  style={{ width: '55%', background: 'linear-gradient(90deg, transparent, rgba(79,179,158,.18) 50%, transparent)' }} />
                <div
                  ref={stageRef}
                  className="absolute left-0 top-0"
                  style={{ width: stageW, height: stageH, transform: `translate(${view.tx}px, ${view.ty}px) scale(${view.zoom})`, transformOrigin: '0 0', transition: smooth && !reduced ? 'transform 0.24s cubic-bezier(0.22, 1, 0.36, 1)' : 'none' }}
                  onMouseLeave={() => setFocus(null)}
                >
                  {/* SVG 连线层:虚线 + 双箭头 marker,dash 疏密表关联度 */}
                  <svg
                    className="pointer-events-none absolute inset-0"
                    style={{ overflow: 'visible' }}
                    width={stageW}
                    height={stageH}
                    aria-hidden
                  >
                    <defs>
                      <marker
                        id="arrow-on"
                        viewBox="0 0 10 10"
                        refX="8"
                        refY="5"
                        markerWidth="6"
                        markerHeight="6"
                        orient="auto-start-reverse"
                      >
                        <path d="M0,1 L9,5 L0,9" fill="none" stroke="rgba(79,179,158,.9)" strokeWidth="1.5" />
                      </marker>
                      <marker
                        id="arrow-dim"
                        viewBox="0 0 10 10"
                        refX="8"
                        refY="5"
                        markerWidth="6"
                        markerHeight="6"
                        orient="auto-start-reverse"
                      >
                        <path d="M0,1 L9,5 L0,9" fill="none" stroke="rgba(79,179,158,.4)" strokeWidth="1.5" />
                      </marker>
                      {/* 声呐环柔散滤镜(仅挂静态 rings 组,绝不挂节点) */}
                      <filter id="ring-glow" x="-8%" y="-8%" width="116%" height="116%">
                        <feGaussianBlur in="SourceGraphic" stdDeviation="0.8" result="b" />
                        <feComposite in="SourceGraphic" in2="b" operator="over" />
                      </filter>
                    </defs>

                    {/* Viridian 声呐环(由内向外 opacity 衰减)+ 准星 */}
                    <g filter="url(#ring-glow)">
                      <circle cx={cx} cy={cy} r={radius} fill="none" stroke="#2E8F7C" strokeWidth={0.6} opacity={0.04} />
                      <circle cx={cx} cy={cy} r={radius * 0.78} fill="none" stroke="#2E8F7C" strokeWidth={0.8} opacity={0.07} />
                      <circle cx={cx} cy={cy} r={radius * 0.56} fill="none" stroke="#2E8F7C" strokeWidth={1} opacity={0.12} />
                      <circle cx={cx} cy={cy} r={radius * 0.34} fill="none" stroke="#2E8F7C" strokeWidth={1} opacity={0.22} />
                      <line x1={cx - radius} y1={cy} x2={cx + radius} y2={cy} stroke="rgba(46,143,124,.05)" strokeWidth={0.6} strokeDasharray="3 9" />
                      <line x1={cx} y1={cy - radius} x2={cx} y2={cy + radius} stroke="rgba(46,143,124,.05)" strokeWidth={0.6} strokeDasharray="3 9" />
                    </g>

                    {/* 边层:双层叠加(粗辉散底 + 细实线),Viridian 配色 */}
                    {(graph?.edges || []).map((e, i) => {
                      if (!visibleIds.has(e.from) || !visibleIds.has(e.to)) return null
                      const a = posById.get(e.from); const b = posById.get(e.to)
                      if (!a || !b) return null
                      const involved = !neighborIds || (neighborIds.has(e.from) && neighborIds.has(e.to))
                      const lit = !!focus && involved
                      const opacity = neighborIds ? (involved ? 1 : 0.05) : 0.55 + e.strength * 0.06
                      const dx = b.x - a.x, dy = b.y - a.y; const len = Math.hypot(dx, dy) || 1; const pad = 30
                      const x1 = a.x + (dx / len) * pad, y1 = a.y + (dy / len) * pad
                      const x2 = b.x - (dx / len) * pad, y2 = b.y - (dy / len) * pad
                      const dash = dashFor(e.strength)
                      return (
                        <g key={`${e.from}->${e.to}-${i}`} opacity={opacity} style={{ transition: 'opacity .18s ease' }}>
                          <line x1={x1} y1={y1} x2={x2} y2={y2} strokeLinecap="round"
                            stroke={lit ? 'rgba(79,179,158,.16)' : 'rgba(79,179,158,.08)'} strokeWidth={lit ? 5 : 3.5}
                            strokeDasharray={dash} />
                          <line x1={x1} y1={y1} x2={x2} y2={y2}
                            stroke={lit ? '#4FB39E' : 'rgba(79,179,158,.24)'} strokeWidth={lit ? 1.8 : 1.2}
                            strokeDasharray={dash} opacity={lit ? 0.85 : 1}
                            markerStart={lit ? 'url(#arrow-on)' : 'url(#arrow-dim)'}
                            markerEnd={lit ? 'url(#arrow-on)' : 'url(#arrow-dim)'}
                          />
                        </g>
                      )
                    })}
                  </svg>

                  {/* 节点层 */}
                  {placed.map((p) => {
                    const isNew = !prevIdsRef.current.has(p.node.id)
                    if (isNew && p.node.ring > revealRing) return null
                    const dimmed = !!neighborIds && !neighborIds.has(p.node.id)
                    const active = focus === p.node.id
                    const delay = p.node.kind === 'root' ? 0.05 + p.node.rootIndex * 0.06 : 0.2
                    const tint = p.node.groupKind === 'region' && p.node.market ? marketColor(p.node.market, markets) : undefined
                    return (
                      <NodeChip key={p.node.id} node={p.node} x={p.x} y={p.y} originX={p.originX} originY={p.originY}
                        fontSize={p.fontSize} dimmed={dimmed} active={active} delay={delay} reduced={reduced}
                        tint={tint} instant={!isNew} onEnter={() => setFocus(p.node.id)} onLeave={() => setFocus(null)} />
                    )
                  })}

                  {/* 中心锚点:仅多根时显示——单根时圆心已有根节点 chip,装饰块会与之重影,故隐藏 */}
                  {graph && graph.roots.length > 1 && (
                    <div
                      className="pointer-events-none absolute left-1/2 top-1/2 flex -translate-x-1/2 -translate-y-1/2 flex-col items-center gap-0.5 rounded-[10px] px-4 py-2 text-center"
                      aria-hidden
                      style={{ background: 'rgba(8,15,13,.80)', border: '1px solid rgba(79,179,158,.18)', boxShadow: '0 0 0 5px rgba(46,143,124,.06), 0 0 0 10px rgba(46,143,124,.03), var(--shadow-2)' }}
                    >
                      <div className="font-mono text-[10px] font-bold tracking-[0.3em]" style={{ color: 'var(--color-brandd)', opacity: 0.72 }}>
                        RADAR
                      </div>
                      <div className="font-mono text-[11px]" style={{ color: 'var(--text-tertiary)' }}>
                        {graph.roots.length} 个方向
                      </div>
                    </div>
                  )}
                </div>
                </div>
                {/* 缩放/平移控制条 */}
                <div
                  className="absolute bottom-3 right-3 flex select-none items-center gap-0.5 rounded-[10px] px-1.5 py-1"
                  style={{ background: 'var(--surface-glass)', border: '1px solid var(--border-subtle)', boxShadow: 'var(--shadow-2), inset 0 1px 0 var(--border-inset)', backdropFilter: 'blur(16px) saturate(160%)', WebkitBackdropFilter: 'blur(16px) saturate(160%)' }}
                >
                  <button type="button" aria-label="缩小" onClick={() => zoomBtn(0.83)} className="flex h-8 w-8 items-center justify-center rounded-[6px] text-[18px] leading-none cursor-pointer hover:bg-white/10" style={{ color: 'var(--text-secondary)' }}>−</button>
                  <button type="button" onClick={reset100} title="重置 100%" className="min-w-[46px] rounded-[6px] px-1 text-center font-mono text-[11px] font-medium cursor-pointer hover:bg-white/10" style={{ color: 'var(--color-brandd)' }}>{Math.round(view.zoom * 100)}%</button>
                  <button type="button" aria-label="放大" onClick={() => zoomBtn(1.2)} className="flex h-8 w-8 items-center justify-center rounded-[6px] text-[18px] leading-none cursor-pointer hover:bg-white/10" style={{ color: 'var(--text-secondary)' }}>＋</button>
                  <span className="mx-1 h-4 w-px" style={{ background: 'var(--border-subtle)' }} />
                  <button type="button" onClick={() => fitView(true)} className="flex h-8 items-center rounded-[6px] px-2.5 text-[12px] cursor-pointer hover:bg-white/10" style={{ color: 'var(--text-secondary)' }}>适应</button>
                </div>
                {pending && (
                  <RegionPicker sentence={pending.sentence} suggestions={pending.suggestions}
                    onConfirm={confirmRegions} onCancel={() => setPending(null)} />
                )}
                </div>
              </motion.section>
          )}
        </AnimatePresence>
      </main>
    </div>
  )
}
