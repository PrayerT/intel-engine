import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type CSSProperties,
  type FormEvent,
} from 'react'
import { useSearchParams, useNavigate } from 'react-router-dom'
import { ArrowRight, FloppyDisk, ArrowCounterClockwise } from '@phosphor-icons/react'
import { motion, AnimatePresence, useReducedMotion } from 'motion/react'
import { Header } from '../components/Header'

/* ============================================================================
 * 关键词分析页 —— 动效风格A「数据可视化 · 精密科技」· 转换手法A「中心发射」
 *
 * 一句话需求 → 碎纸拆解 → 清洗去停用词 → 根词聚心 → 新词从根词发射裂变成圈 → 网状图。
 * 整体冷静精密、像情报终端:字符精确散裂错位 / 根词为源点向外迸发 /
 * 网状图严谨对称 circular / 虚线双箭头 / 关联度用 dash 间隔精确表达。
 *
 * 三大叙事块之间用 AnimatePresence 交叉淡入淡出,不再硬切块:
 *   idle(待输入) ⇄ shred/clean(碎纸·清洗) ⇄ graph(发射·成网)
 *
 * 7 阶段状态机:
 *   idle   待输入(漂浮示例气泡 + 轮播 placeholder + 确认箭头)
 *   shred  碎纸(整句逐字/分词精确散裂飞散)
 *   clean  清洗(停用词变灰湮灭,保留有效根 token)
 *   round1 第一轮·细化替换(根词聚心 → refine 从根词发射飞向外圈, 连线随之从中心生长)
 *   round2 第二轮·关联扩展 + 隐藏 token(relate / amber hidden 再补入)
 *   web    成网(对称 circular + 虚线双箭头 + dash 表关联度 + hover 高亮)
 *   saved  确认保存(写 localStorage 'customRadar' → /login?kw=主根词)
 *
 * 「中心发射」叙事:清洗后根词聚到圆心(单根)/内圈(多根);round1 时 refine 新词
 * 像从所属根词「发射/裂变」出去,沿射线飞到外圈定位,连线随之从根词生长;原始根词
 * 同时半透明置顶为「替换前」存照,让"把根词替换/展开为新词"这一步肉眼可见。
 *
 * 纯前端:主样例「墨西哥/鞋子/市场」精调到极致;任意输入走规则分词 + 通用兜底,
 * 保证任何输入都跑完整流程不报错不卡死。prefers-reduced-motion 直达网状图。
 * ==========================================================================*/

type Phase = 'idle' | 'shred' | 'clean' | 'round1' | 'round2' | 'web' | 'saved'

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
  return roots.slice(0, 4) // 控制根数 → 三轮后总节点 ~16-24
}

/** 取某根词的三轮映射:命中预设走预设,否则用通用池(按索引错位,避免雷同)。 */
function mapFor(root: string, idx: number): RoundMap {
  const preset = PRESET[root]
  if (preset) return preset
  const pick = (pool: ReadonlyArray<string>, n: number, off: number) =>
    Array.from({ length: n }, (_, k) => pool[(off + k) % pool.length])
  return {
    refine: [root, ...pick(POOL_REFINE, 1, idx)],
    relate: pick(POOL_RELATE, 2, idx),
    hidden: pick(POOL_HIDDEN, 2, idx + 1),
  }
}

/* --------------------------------------------------------------- 图数据结构 */

type NodeKind = 'root' | 'expand' | 'hidden'
/** 入场轮次:1 = 第一轮(root + refine);2 = 第二轮(relate + hidden)。 */
type Gen = 1 | 2

interface GraphNode {
  id: string
  label: string
  kind: NodeKind
  /** 细分来源:root / refine / relate / hidden(kind 仍保留 root|expand|hidden 控色)。 */
  role: 'root' | 'refine' | 'relate' | 'hidden'
  gen: Gen // 入场轮次
  root: string // 所属根词,用于 hover 关联 + 发射源定位
  rootIndex: number // 第几个根词(0..n-1),决定内圈位置 / 射线方向
  spoke: number // 该根词下扩展词的序号,决定沿根词射线散开的偏角
  spokeTotal: number // 该根词下扩展词总数(用于均分偏角)
  angle: number // 最终落位角(弧度);单根=纯射线均分,多根=围绕根词射线扇出
}

interface GraphEdge {
  from: string
  to: string
  gen: Gen // 边的入场轮次:1 只画 root→refine;2 补 relate/hidden 及根间连线
  /** 关联度 1(弱)~3(强):决定虚线疏密(越强越密)。 */
  strength: number
}

interface Graph {
  nodes: GraphNode[]
  edges: GraphEdge[]
  mainRoot: string
  roots: string[] // 清洗后的有效根词(用于「替换前」半透明置顶存照)
}

/* 用 RoundMap 列表 + 根词序列统一组装图(本地与 AI 共用,保证边/角度/gen 一致)。 */
function assemble(rootList: string[], maps: RoundMap[]): Graph {
  const nodes: GraphNode[] = []
  const edges: GraphEdge[] = []
  const seen = new Set<string>()
  const rootCount = rootList.length || 1

  const add = (
    label: string,
    kind: NodeKind,
    role: GraphNode['role'],
    gen: Gen,
    root: string,
    rootIndex: number,
  ): string | null => {
    const id = `${role}:${label}`
    if (seen.has(id)) return null
    seen.add(id)
    nodes.push({
      id,
      label,
      kind,
      role,
      gen,
      root,
      rootIndex,
      spoke: 0,
      spokeTotal: 1,
      angle: 0,
    })
    return id
  }

  rootList.forEach((root, idx) => {
    const m = maps[idx]
    const rootId = add(root, 'root', 'root', 1, root, idx)
    const refineIds: string[] = []
    // 第一轮:细化替换词,gen=1;边 root→refine 也是 gen=1
    m.refine.forEach((label) => {
      if (label === root) return // 避免根词与自身重复成节点
      const id = add(label, 'expand', 'refine', 1, root, idx)
      if (id) refineIds.push(id)
      if (id && rootId) edges.push({ from: rootId, to: id, gen: 1, strength: 3 })
    })
    // 第二轮:关联词挂在第一轮细化词上(次强关联),gen=2
    m.relate.forEach((label, k) => {
      const id = add(label, 'expand', 'relate', 2, root, idx)
      const anchor = refineIds[k % Math.max(refineIds.length, 1)] || rootId
      if (id && anchor) edges.push({ from: anchor, to: id, gen: 2, strength: 2 })
    })
    // 第二轮:隐藏 token 挂根(弱但高价值关联,虚线最疏),gen=2
    m.hidden.forEach((label) => {
      const id = add(label, 'hidden', 'hidden', 2, root, idx)
      if (id && rootId) edges.push({ from: rootId, to: id, gen: 2, strength: 1 })
    })
  })

  // 多根之间:相邻根词互连一条弱关联线(gen=2,成网后才补)
  const rootIds = nodes.filter((n) => n.kind === 'root').map((n) => n.id)
  for (let k = 0; k < rootIds.length - 1; k += 1) {
    edges.push({ from: rootIds[k], to: rootIds[k + 1], gen: 2, strength: 1 })
  }

  /* ---- 「中心发射」布局角度 ----
   * 单根:扩展词均分整圈(纯射线发射,根在圆心 r=0)。
   * 多根:每个根占一个扇区(围绕该根的射线方向),其扩展词在扇区内扇形散开,
   *       体现"每个根词各自向外迸发出新词"。 */
  rootList.forEach((_root, idx) => {
    const kids = nodes.filter((n) => n.kind !== 'root' && n.rootIndex === idx)
    const total = Math.max(kids.length, 1)
    // 该根词的主射线方向(多根均分一圈;单根任意,扩展词会铺满)
    const base = rootCount === 1 ? -Math.PI / 2 : (idx / rootCount) * Math.PI * 2 - Math.PI / 2
    // 扇区张角:多根时每根占 ~80% 的均分扇区,留缝隙;单根铺满整圈
    const span = rootCount === 1 ? Math.PI * 2 : (Math.PI * 2 / rootCount) * 0.82
    kids.forEach((kid, k) => {
      kid.spoke = k
      kid.spokeTotal = total
      if (rootCount === 1) {
        // 整圈均分(发射成完整一圈)
        kid.angle = base + (k / total) * Math.PI * 2
      } else {
        // 扇区内居中扇形展开
        const t = total === 1 ? 0.5 : k / (total - 1)
        kid.angle = base + (t - 0.5) * span
      }
    })
    // 根节点自身角度(多根:落在内圈,沿主射线方向;单根:圆心,角度无意义)
    const rootNode = nodes.find((n) => n.kind === 'root' && n.rootIndex === idx)
    if (rootNode) rootNode.angle = base
  })

  return {
    nodes,
    edges,
    mainRoot: rootList[0] || '关键词',
    roots: rootList.slice(),
  }
}

/** 由根词构建完整三轮图(本地预设规则)。 */
function buildGraph(roots: string[]): Graph {
  const maps = roots.map((root, idx) => mapFor(root, idx))
  return assemble(roots, maps)
}

/* ----------------------------------------------------- AI 接入(后端 /api/analyze) */

interface AIGroup {
  root: string
  refine: string[]
  relate: string[]
  hidden: string[]
}
interface AIData {
  roots: string[]
  groups: AIGroup[]
}

/** 后端 API base:生产由 VITE_API_BASE 注入(OSS+CDN 部署时指向 intel-api 域名),开发留空走 vite 代理。 */
const API_BASE = (import.meta.env.VITE_API_BASE as string) || ''

/** 调后端 AI 分析;空结果或失败则抛错(调用方回退本地预设)。 */
async function fetchAnalyze(sentence: string): Promise<AIData> {
  const r = await fetch(API_BASE + '/api/analyze?q=' + encodeURIComponent(sentence))
  if (!r.ok) throw new Error('analyze http ' + r.status)
  const d = await r.json()
  const groups: AIGroup[] = Array.isArray(d.groups)
    ? d.groups.filter((g: Partial<AIGroup>): g is AIGroup => !!g && typeof g.root === 'string' && !!g.root)
    : []
  if (!groups.length) throw new Error('analyze empty')
  const roots: string[] = Array.isArray(d.roots) && d.roots.length ? d.roots : groups.map((g) => g.root)
  return { roots, groups }
}

/** 用 AI 返回的 groups 建图(复用 assemble,边/角度/gen 逻辑与本地一致)。 */
function buildGraphFromAI(data: AIData): Graph {
  const groups = data.groups.slice(0, 4)
  const rootList = groups.map((g) => g.root)
  const maps: RoundMap[] = groups.map((g) => ({
    refine: (g.refine || []).slice(0, 3),
    relate: (g.relate || []).slice(0, 3),
    hidden: (g.hidden || []).slice(0, 3),
  }))
  const graph = assemble(rootList, maps)
  graph.mainRoot = data.roots[0] || groups[0]?.root || '关键词'
  return graph
}

/* ------------------------------------------------------------------ 几何/工具 */

function polar(cx: number, cy: number, r: number, angle: number) {
  return { x: cx + r * Math.cos(angle), y: cy + r * Math.sin(angle) }
}

/** 关联度 → 虚线疏密:精确表达,越强越密(dash 越长、gap 越小)。 */
function dashFor(strength: number): string {
  if (strength >= 3) return '8 3'
  if (strength === 2) return '5 6'
  return '2 9'
}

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
  const cleaning =
    phase === 'clean' || phase === 'round1' || phase === 'round2' || phase === 'web'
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

/** 单个网状图节点(绝对定位,圆周坐标)。
 *  「中心发射」:扩展词初始落在所属根词位置(发射源),向外飞到 (x,y) 定位。 */
function NodeChip({
  node,
  x,
  y,
  originX,
  originY,
  dimmed,
  active,
  delay,
  reduced,
  onEnter,
  onLeave,
}: {
  node: GraphNode
  x: number
  y: number
  originX: number // 发射源 x(根节点位置;根自身=自身位置)
  originY: number // 发射源 y
  dimmed: boolean
  active: boolean
  delay: number
  reduced: boolean | null
  onEnter: () => void
  onLeave: () => void
}) {
  const isRoot = node.kind === 'root'
  const isHidden = node.kind === 'hidden'
  const isExpand = node.kind === 'expand'

  const palette: CSSProperties = isRoot
    ? {
        color: '#06120F',
        background: 'var(--color-brandd)',
        border: '1px solid var(--color-brandd)',
        fontWeight: 600,
      }
    : isHidden
      ? {
          color: 'var(--color-amber)',
          background: 'rgba(180,121,31,.10)',
          border: '1px solid rgba(180,121,31,.45)',
          fontWeight: 500,
        }
      : {
          color: 'rgba(255,255,255,.92)',
          background: 'rgba(255,255,255,.06)',
          border: '1px solid rgba(255,255,255,.16)',
          fontWeight: 500,
        }

  // 发射偏移:扩展词从根词位置「裂变」出发,飞到自身定位(x,y)。根节点不发射。
  const launchX = isRoot ? 0 : originX - x
  const launchY = isRoot ? 0 : originY - y

  return (
    <motion.button
      type="button"
      onMouseEnter={onEnter}
      onMouseLeave={onLeave}
      onFocus={onEnter}
      onBlur={onLeave}
      className="absolute z-10 inline-flex min-h-[44px] -translate-x-1/2 -translate-y-1/2 cursor-pointer items-center gap-1.5 rounded-full px-3.5 text-[12.5px] leading-none whitespace-nowrap"
      style={{
        left: x,
        top: y,
        fontFamily: isHidden ? 'var(--font-mono)' : 'var(--font-sans)',
        ...palette,
      }}
      initial={
        reduced
          ? { opacity: 1, scale: 1, x: 0, y: 0 }
          : isExpand || isHidden
            ? { opacity: 0, scale: 0.4, x: launchX, y: launchY }
            : { opacity: 0, scale: 0.55, x: 0, y: 0 }
      }
      animate={{
        opacity: dimmed ? 0.16 : 1,
        scale: active ? 1.08 : 1,
        x: 0,
        y: 0,
        boxShadow: active
          ? isRoot
            ? '0 0 0 4px rgba(79,179,158,.20)'
            : isHidden
              ? '0 0 0 4px rgba(180,121,31,.18)'
              : '0 0 0 4px rgba(255,255,255,.10)'
          : '0 0 0 0 transparent',
      }}
      transition={
        reduced
          ? { duration: 0 }
          : {
              duration: 0.6,
              ease: [0.16, 1, 0.3, 1],
              delay,
              opacity: { duration: 0.4, delay },
            }
      }
    >
      {isHidden && (
        <span
          className="inline-block h-1.5 w-1.5 shrink-0 rounded-full"
          style={{ background: 'var(--color-amber)' }}
          aria-hidden
        />
      )}
      {node.label}
    </motion.button>
  )
}

/* -------------------------------------------------------------------- 主组件 */

export function CustomizePage() {
  const [sp] = useSearchParams()
  const nav = useNavigate()
  const reduced = useReducedMotion()

  const initKw = sp.get('kw') || ''
  const [kw, setKw] = useState(initKw)
  const [phase, setPhase] = useState<Phase>('idle')

  const [phIdx, setPhIdx] = useState(0) // 轮播 placeholder 索引
  const [focus, setFocus] = useState<string | null>(null) // 网状图 hover 焦点
  const stageRef = useRef<HTMLDivElement | null>(null)
  const [stage, setStage] = useState({ w: 720, h: 540 })

  // 计时器集中清理
  const timers = useRef<number[]>([])
  const clearTimers = useCallback(() => {
    timers.current.forEach((t) => window.clearTimeout(t))
    timers.current = []
  }, [])
  useEffect(() => () => clearTimers(), [clearTimers])

  // 流水线:确认时锁定句子 → 分词 → 清洗 → 建图(纯函数 memo,任意输入安全)
  const [submitted, setSubmitted] = useState('')
  const [aiData, setAiData] = useState<AIData | null>(null)
  const [aiError, setAiError] = useState(false)
  const [disc, setDisc] = useState<{ phase: string; region: string; done: boolean; sources: { domain: string; name: string; tier: string; status: string; rss: boolean }[] } | null>(null)
  const discStarted = useRef(false)
  const pollRef = useRef<number | null>(null)
  const tokens = useMemo(() => (submitted ? segment(submitted) : []), [submitted])
  const shards = useMemo(() => (tokens.length ? buildShards(tokens) : []), [tokens])
  const roots = useMemo(() => (tokens.length ? cleanRoots(tokens) : []), [tokens])
  // 图优先用 AI 返回;AI 失败时回退本地预设规则
  const graph = useMemo<Graph | null>(() => {
    if (aiData) return buildGraphFromAI(aiData)
    if (aiError && roots.length) return buildGraph(roots)
    return null
  }, [aiData, aiError, roots])

  /* placeholder 轮播:仅 idle 且输入为空时运行 */
  useEffect(() => {
    if (phase !== 'idle' || kw.trim()) return
    const id = window.setInterval(() => setPhIdx((p) => (p + 1) % SAMPLES.length), 2500)
    return () => window.clearInterval(id)
  }, [phase, kw])

  /* 网状图容器测量(ResizeObserver,无逐帧 setState → 响应式半径) */
  useEffect(() => {
    const el = stageRef.current
    if (!el) return
    const ro = new ResizeObserver((entries) => {
      const r = entries[0]?.contentRect
      if (r) setStage({ w: r.width, h: r.height })
    })
    ro.observe(el)
    return () => ro.disconnect()
  }, [phase])

  /* 阶段推进链:confirm → shred → clean → round1 → round2 → web。
   * 直接由事件处理器调用(传入锁定的句子),不走 effect,避免级联渲染。 */
  const runSequence = useCallback((sentence: string) => {
    setSubmitted(sentence)
    setAiData(null)
    setAiError(false)
    clearTimers()
    // 并行发起 AI 分析(碎纸/清洗动画期间等待返回)
    fetchAnalyze(sentence)
      .then(setAiData)
      .catch(() => setAiError(true))
    if (reduced) {
      // 降级:停在 clean,等 AI 返回后由下方 effect 直达网状图
      setPhase('clean')
      return
    }
    setPhase('shred')
    timers.current.push(window.setTimeout(() => setPhase('clean'), 1300))
  }, [clearTimers, reduced])

  const confirm = (e?: FormEvent) => {
    e?.preventDefault()
    const v = kw.trim()
    if (!v) return
    runSequence(v)
  }

  const reset = () => {
    clearTimers()
    setSubmitted('')
    setFocus(null)
    setAiData(null)
    setAiError(false)
    setDisc(null)
    discStarted.current = false
    if (pollRef.current) {
      window.clearInterval(pollRef.current)
      pollRef.current = null
    }
    setPhase('idle')
  }

  // clean 阶段:等 AI 返回(或失败回退)后,推进三轮成网
  useEffect(() => {
    if (phase !== 'clean') return
    if (!aiData && !aiError) return
    if (reduced) {
      setPhase('web')
      return
    }
    // 节律略放慢,给「根词聚心 → 发射成圈 → 补关联」留足呼吸
    const seq: Array<[number, Phase]> = [
      [900, 'round1'],
      [2400, 'round2'],
      [3900, 'web'],
    ]
    seq.forEach(([ms, p]) => timers.current.push(window.setTimeout(() => setPhase(p), ms)))
  }, [phase, aiData, aiError, reduced])

  // web 阶段:发起异步发现(秒回 job_id),轮询 /api/discover_status 渐进展示直到 done
  useEffect(() => {
    if (phase !== 'web' || discStarted.current || !submitted) return
    discStarted.current = true
    fetch(API_BASE + '/api/discover?q=' + encodeURIComponent(submitted))
      .then((r) => r.json())
      .then((d) => {
        const jid = d.job_id
        if (!jid) return
        const poll = () => {
          fetch(API_BASE + '/api/discover_status?id=' + jid)
            .then((r) => r.json())
            .then((j) => {
              setDisc(j)
              if (j.done && pollRef.current) {
                window.clearInterval(pollRef.current)
                pollRef.current = null
              }
            })
            .catch(() => {})
        }
        poll()
        pollRef.current = window.setInterval(poll, 3000)
      })
      .catch(() => {})
  }, [phase, submitted])

  // 卸载时清理轮询
  useEffect(() => () => { if (pollRef.current) window.clearInterval(pollRef.current) }, [])

  const save = () => {
    if (!graph) return
    try {
      const payload = {
        query: submitted,
        nodes: graph.nodes.map((n) => ({ id: n.id, label: n.label, kind: n.kind, root: n.root })),
        edges: graph.edges,
        mainRoot: graph.mainRoot,
        savedAt: Date.now(),
      }
      window.localStorage.setItem('customRadar', JSON.stringify(payload))
    } catch {
      // localStorage 不可用时静默降级,不阻断跳转
    }
    setPhase('saved')
    const main = graph.mainRoot
    timers.current.push(window.setTimeout(() => nav('/login?kw=' + encodeURIComponent(main)), 600))
  }

  /* ----- 网状图几何(「中心发射」:根聚心/内圈,扩展词在外圈) ----- */
  const cx = stage.w / 2
  const cy = stage.h / 2
  const radius = Math.max(120, Math.min(stage.w, stage.h) / 2 - 84)
  // 多根时根词落在内圈小环;单根落在正圆心(r=0)
  const rootCount = graph ? graph.roots.length : 1
  const innerR = rootCount <= 1 ? 0 : Math.max(58, radius * 0.34)

  const placed = useMemo(() => {
    if (!graph) return []
    return graph.nodes.map((n) => {
      const r = n.kind === 'root' ? innerR : radius
      return { node: n, ...polar(cx, cy, r, n.angle) }
    })
  }, [graph, cx, cy, radius, innerR])

  const posById = useMemo(() => {
    const m = new Map<string, { x: number; y: number }>()
    placed.forEach((p) => m.set(p.node.id, { x: p.x, y: p.y }))
    return m
  }, [placed])

  // 每个扩展词的「发射源」= 其所属根节点位置(用于从根词裂变飞出)
  const originById = useMemo(() => {
    const rootPos = new Map<number, { x: number; y: number }>()
    placed.forEach((p) => {
      if (p.node.kind === 'root') rootPos.set(p.node.rootIndex, { x: p.x, y: p.y })
    })
    const m = new Map<string, { x: number; y: number }>()
    placed.forEach((p) => {
      const src = rootPos.get(p.node.rootIndex) || { x: cx, y: cy }
      m.set(p.node.id, src)
    })
    return m
  }, [placed, cx, cy])

  // hover 时:与焦点节点相连的边/节点高亮,其余淡化
  const neighborIds = useMemo(() => {
    if (!focus || !graph) return null
    const set = new Set<string>([focus])
    graph.edges.forEach((e) => {
      if (e.from === focus) set.add(e.to)
      if (e.to === focus) set.add(e.from)
    })
    return set
  }, [focus, graph])

  // 当前阶段允许入场的最大轮次:round1 只显示 gen=1;round2/web/saved 显示全部
  const maxGen: Gen = phase === 'round1' ? 1 : 2

  /* 三大叙事块归并为单一 AnimatePresence 的 stage key,实现交叉淡入淡出 */
  const block: 'idle' | 'shred' | 'graph' =
    phase === 'idle'
      ? 'idle'
      : phase === 'shred' || phase === 'clean'
        ? 'shred'
        : 'graph'

  /* 顶部步骤指示(情报终端编号) */
  const stepLabel: Record<Phase, string> = {
    idle: '00 · 等待需求输入',
    shred: '01 · 分词拆解',
    clean: '02 · 清洗停用词',
    round1: '03 · 第一轮 · 根词发射 · 细化替换',
    round2: '04 · 第二轮 · 关联扩展',
    web: '05 · 关键词情报网络',
    saved: '06 · 已保存雷达',
  }

  // 交叉淡入淡出的统一过渡(reduced 时瞬时)
  const crossfade = reduced
    ? { duration: 0 }
    : { duration: 0.55, ease: [0.16, 1, 0.3, 1] as const }

  /* ---------------------------------------------------------------- 渲染 */
  return (
    <div className="flex min-h-[100dvh] flex-col overflow-x-hidden bg-night" style={{ color: '#fff' }}>
      <Header />

      <main className="relative flex flex-1 flex-col">
        {/* 顶部步骤指示条(情报终端 HUD) */}
        <div className="w-full border-b" style={{ borderColor: 'rgba(255,255,255,.08)' }}>
          <div className="mx-auto flex w-full max-w-[1120px] items-center gap-2.5 px-6 py-3">
            <span className="h-1.5 w-1.5 rounded-full bg-brandd pulse-dot" />
            <span
              className="font-mono text-[11px] tracking-[0.14em]"
              style={{ color: 'rgba(255,255,255,.5)' }}
            >
              <AnimatePresence mode="wait" initial={false}>
                <motion.span
                  key={phase}
                  className="inline-block"
                  initial={reduced ? false : { opacity: 0, y: 4 }}
                  animate={{ opacity: 1, y: 0 }}
                  exit={reduced ? undefined : { opacity: 0, y: -4 }}
                  transition={{ duration: 0.3 }}
                >
                  {stepLabel[phase]}
                </motion.span>
              </AnimatePresence>
            </span>
          </div>
        </div>

        {/* ============ 三大叙事块统一交叉淡入淡出(idle / shred·clean / graph) ============ */}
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
                  拆解 → 清洗 → 三轮扩展 → 成网。点四周示例,或自己写一句。
                </p>

                <form onSubmit={confirm} className="relative mx-auto flex items-center gap-2">
                  <div
                    className="flex min-h-[56px] flex-1 items-center gap-2.5 rounded-full px-5 transition-all"
                    style={{
                      background: 'rgba(255,255,255,.06)',
                      border: '1px solid rgba(255,255,255,.16)',
                      boxShadow: '0 8px 40px rgba(0,0,0,.35)',
                    }}
                  >
                    <span className="select-none font-mono text-[13px] text-brandd" aria-hidden>
                      &gt;_
                    </span>
                    <input
                      autoFocus
                      value={kw}
                      onChange={(e) => setKw(e.target.value)}
                      placeholder={SAMPLES[phIdx]}
                      aria-label="输入你的外贸需求"
                      className="min-w-0 flex-1 bg-transparent text-[16px] outline-none placeholder:text-[rgba(255,255,255,.34)] sm:text-[17px]"
                      style={{ color: '#fff' }}
                    />
                  </div>
                  <AnimatePresence>
                    {kw.trim() && (
                      <motion.button
                        type="submit"
                        aria-label="确认,开始拆解"
                        className="flex h-[56px] w-[56px] shrink-0 cursor-pointer items-center justify-center rounded-full"
                        style={{ background: 'var(--color-brand)', color: '#fff' }}
                        initial={{ opacity: 0, scale: 0.6, width: 0 }}
                        animate={{ opacity: 1, scale: 1, width: 56 }}
                        exit={{ opacity: 0, scale: 0.6, width: 0 }}
                        transition={{ duration: 0.3, ease: [0.16, 1, 0.3, 1] }}
                        whileHover={{ background: '#2E8F7C' }}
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
              {phase === 'clean' && !aiData && !aiError && (
                <div className="mt-8 flex items-center gap-2 font-mono text-[12px]" style={{ color: 'rgba(255,255,255,.5)' }}>
                  <span className="h-1.5 w-1.5 rounded-full bg-brandd pulse-dot" />
                  AI 正在推演关键词网络…
                </div>
              )}
              {phase === 'clean' && aiError && (
                <div className="mt-8 font-mono text-[12px]" style={{ color: 'var(--color-amber)' }}>
                  AI 暂不可用,已用内置图谱兜底继续
                </div>
              )}
            </motion.section>
          )}

          {/* ===================== 阶段3-6 网状图(发射 → 成网) ===================== */}
          {block === 'graph' && graph && (
            <motion.section
              key="block-graph"
              className="flex flex-1 flex-col items-center px-4 pb-10"
              initial={reduced ? false : { opacity: 0, filter: 'blur(3px)' }}
              animate={{ opacity: 1, filter: 'blur(0px)' }}
              exit={reduced ? { opacity: 0 } : { opacity: 0 }}
              transition={crossfade}
            >
              <div className="mb-2 mt-2 text-center">
                <div
                  className="mb-1.5 font-mono text-[11px] tracking-[0.2em]"
                  style={{ color: 'rgba(255,255,255,.4)' }}
                >
                  {phase === 'round1'
                    ? 'NET · 第一轮 · 根词发射 · 媒体/官方常用词'
                    : phase === 'round2'
                      ? 'NET · 第二轮 · 关联扩展 + 隐藏盲点'
                      : 'NET · 关键词情报网络'}
                </div>
                <p className="text-[13px]" style={{ color: 'rgba(255,255,255,.55)' }}>
                  {phase === 'round2' || phase === 'web' || phase === 'saved' ? (
                    <>
                      亮绿为根词、白色为扩展、
                      <span style={{ color: 'var(--color-amber)' }}>琥珀为你没想到的高相关盲点</span>
                      ;虚线越密 = 关联越强,悬停可高亮脉络。
                    </>
                  ) : (
                    '根词聚到中心,新词从根词发射飞出、围成一圈 —— 这就是「替换/展开为新词」'
                  )}
                </p>
              </div>

              {/* 「替换前」存照:清洗后的有效根词半透明置顶,与中心新词形成「前→后」对照 */}
              <div
                className="mb-1 flex flex-wrap items-center justify-center gap-x-3 gap-y-1.5"
                aria-hidden
              >
                <span className="font-mono text-[10px] tracking-[0.18em]" style={{ color: 'rgba(255,255,255,.3)' }}>
                  替换前 ·
                </span>
                {graph.roots.map((r) => (
                  <motion.span
                    key={`ghost-${r}`}
                    className="font-disp text-[13px] leading-none"
                    style={{ color: 'rgba(255,255,255,.34)', textDecoration: 'none' }}
                    initial={reduced ? false : { opacity: 0, y: -6 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={{ duration: 0.4, ease: [0.16, 1, 0.3, 1] }}
                  >
                    {r}
                  </motion.span>
                ))}
                <ArrowRight size={12} weight="bold" style={{ color: 'rgba(79,179,158,.7)' }} />
                <span className="font-mono text-[10px] tracking-[0.18em]" style={{ color: 'rgba(79,179,158,.7)' }}>
                  发射成新词
                </span>
              </div>

              {/* 网状图舞台 */}
              <div
                ref={stageRef}
                className="relative w-full"
                style={{ maxWidth: 760, height: 'min(62vh, 540px)', minHeight: 380 }}
                onMouseLeave={() => setFocus(null)}
              >
                {/* SVG 连线层:虚线 + 双箭头 marker,dash 疏密表关联度,分轮生长 */}
                <svg
                  className="pointer-events-none absolute inset-0 h-full w-full"
                  style={{ overflow: 'visible' }}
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
                      <path d="M0,1 L9,5 L0,9" fill="none" stroke="rgba(255,255,255,.2)" strokeWidth="1.5" />
                    </marker>
                  </defs>

                  {/* 同心定位环 + 准星(情报终端感) */}
                  <circle cx={cx} cy={cy} r={radius} fill="none" stroke="rgba(255,255,255,.06)" strokeWidth={1} />
                  <circle cx={cx} cy={cy} r={radius * 0.6} fill="none" stroke="rgba(255,255,255,.05)" strokeWidth={1} />
                  <line x1={cx - radius} y1={cy} x2={cx + radius} y2={cy} stroke="rgba(255,255,255,.04)" strokeWidth={1} />
                  <line x1={cx} y1={cy - radius} x2={cx} y2={cy + radius} stroke="rgba(255,255,255,.04)" strokeWidth={1} />

                  <AnimatePresence>
                    {graph.edges.map((e, i) => {
                      // 分轮画线:round1 只画 gen=1(root→refine);round2+ 才补 gen=2
                      if (e.gen > maxGen) return null
                      const a = posById.get(e.from)
                      const b = posById.get(e.to)
                      if (!a || !b) return null
                      const involved = !neighborIds || (neighborIds.has(e.from) && neighborIds.has(e.to))
                      const lit = !!focus && involved
                      const opacity = neighborIds ? (involved ? 0.92 : 0.05) : 0.32 + e.strength * 0.08
                      // 端点回缩,避免箭头戳进节点
                      const dx = b.x - a.x
                      const dy = b.y - a.y
                      const len = Math.hypot(dx, dy) || 1
                      const pad = 30
                      const x1 = a.x + (dx / len) * pad
                      const y1 = a.y + (dy / len) * pad
                      const x2 = b.x - (dx / len) * pad
                      const y2 = b.y - (dy / len) * pad
                      // round1 的边随发射同步生长(从根词向外),稍晚于节点
                      const growDelay = e.gen === 1 ? 0.35 + (i % 8) * 0.05 : 0.2 + (i % 8) * 0.04
                      return (
                        <motion.line
                          key={`${e.from}->${e.to}-${i}`}
                          x1={x1}
                          y1={y1}
                          x2={x2}
                          y2={y2}
                          stroke={lit ? 'rgba(79,179,158,.85)' : 'rgba(255,255,255,.42)'}
                          strokeWidth={lit ? 1.5 : 1}
                          strokeDasharray={dashFor(e.strength)}
                          markerStart={lit ? 'url(#arrow-on)' : 'url(#arrow-dim)'}
                          markerEnd={lit ? 'url(#arrow-on)' : 'url(#arrow-dim)'}
                          initial={reduced ? { opacity } : { opacity: 0, pathLength: 0 }}
                          animate={{ opacity, pathLength: 1 }}
                          exit={reduced ? { opacity: 0 } : { opacity: 0 }}
                          transition={
                            reduced
                              ? { duration: 0 }
                              : {
                                  opacity: { duration: 0.4, delay: growDelay },
                                  pathLength: { duration: 0.6, delay: growDelay, ease: 'easeOut' },
                                }
                          }
                        />
                      )
                    })}
                  </AnimatePresence>
                </svg>

                {/* 节点层(分轮入场 + 中心发射) */}
                {placed.map((p) => {
                  // 分轮入场:gen 大于当前 maxGen 的节点先不渲染(relate/hidden 第二轮才进)
                  if (p.node.gen > maxGen) return null
                  const dimmed = !!neighborIds && !neighborIds.has(p.node.id)
                  const active = focus === p.node.id
                  const origin = originById.get(p.node.id) || { x: cx, y: cy }
                  // 同根扩展词按 spoke 序号 stagger,营造「逐个裂变发射」节奏
                  const delay =
                    p.node.kind === 'root'
                      ? 0.05 + p.node.rootIndex * 0.06
                      : 0.25 + p.node.spoke * 0.08 + (p.node.gen === 2 ? 0.1 : 0)
                  return (
                    <NodeChip
                      key={p.node.id}
                      node={p.node}
                      x={p.x}
                      y={p.y}
                      originX={origin.x}
                      originY={origin.y}
                      dimmed={dimmed}
                      active={active}
                      delay={delay}
                      reduced={reduced}
                      onEnter={() => setFocus(p.node.id)}
                      onLeave={() => setFocus(null)}
                    />
                  )
                })}

                {/* 中心锚点(柔光) */}
                <div
                  className="pointer-events-none absolute left-1/2 top-1/2 -translate-x-1/2 -translate-y-1/2 text-center"
                  aria-hidden
                >
                  <div className="font-mono text-[10px] tracking-[0.3em]" style={{ color: 'rgba(255,255,255,.26)' }}>
                    RADAR
                  </div>
                  <div className="font-disp text-[15px]" style={{ color: 'rgba(255,255,255,.48)' }}>
                    {graph.mainRoot}
                  </div>
                </div>
              </div>

              {/* 图例 */}
              <div
                className="mb-7 mt-1 flex flex-wrap items-center justify-center gap-x-5 gap-y-2 font-mono text-[11px]"
                style={{ color: 'rgba(255,255,255,.5)' }}
              >
                <span className="flex items-center gap-1.5">
                  <span className="h-2.5 w-2.5 rounded-full" style={{ background: 'var(--color-brandd)' }} /> 根词
                </span>
                <span className="flex items-center gap-1.5">
                  <span className="h-2.5 w-2.5 rounded-full" style={{ background: 'rgba(255,255,255,.5)' }} /> 扩展词
                </span>
                <span className="flex items-center gap-1.5">
                  <span className="h-2.5 w-2.5 rounded-full" style={{ background: 'var(--color-amber)' }} /> 隐藏 token
                </span>
              </div>

              {/* AI 全网发现的信源(异步:秒发起 → 轮询渐进展示) */}
              {(phase === 'web' || phase === 'saved') && disc && (
                <div className="w-full max-w-[760px] mx-auto mb-7">
                  <div className="mb-3 font-mono text-[11px] tracking-[0.2em]" style={{ color: 'rgba(255,255,255,.42)' }}>
                    SRC · AI 全网发现的信源{disc.region ? ` · ${disc.region}` : ''}
                    {!disc.done && <span className="text-brandd"> · 探活验证中…</span>}
                  </div>
                  {disc.phase === 'planning' && (
                    <div className="flex items-center gap-2 text-[13px]" style={{ color: 'rgba(255,255,255,.55)' }}>
                      <span className="h-[7px] w-[7px] rounded-full bg-brandd pulse-dot" />
                      AI 正在规划查询 + 全网搜索…
                    </div>
                  )}
                  {disc.sources.filter((s) => s.status !== 'dead').length > 0 && (
                    <div className="flex flex-wrap gap-2">
                      {disc.sources
                        .filter((s) => s.status !== 'dead')
                        .map((s) => {
                          const verifying = s.status === 'verifying'
                          const tc = s.tier === 'official' ? 'var(--color-brandd)' : s.tier === 'authority' ? 'rgba(255,255,255,.82)' : s.tier === 'local' ? 'rgba(255,255,255,.5)' : 'rgba(255,255,255,.35)'
                          const tl = s.tier === 'official' ? '官方' : s.tier === 'authority' ? '权威' : s.tier === 'local' ? '地方' : '自媒体'
                          return (
                            <span
                              key={s.domain}
                              className="rise inline-flex items-center gap-1.5 rounded-full px-3 py-1.5 text-[12px]"
                              style={{ background: 'rgba(255,255,255,.05)', border: '1px solid rgba(255,255,255,.12)', opacity: verifying ? 0.45 : 1 }}
                            >
                              <span className="h-1.5 w-1.5 rounded-full" style={{ background: verifying ? 'rgba(255,255,255,.4)' : tc }} />
                              <span style={{ color: 'rgba(255,255,255,.9)' }}>{s.name || s.domain}</span>
                              {verifying ? (
                                <span className="font-mono text-[9px]" style={{ color: 'rgba(255,255,255,.4)' }}>验证中</span>
                              ) : (
                                <>
                                  <span className="font-mono text-[10px]" style={{ color: tc }}>{tl}</span>
                                  {s.rss && <span className="font-mono text-[9px] text-brandd">RSS</span>}
                                </>
                              )}
                            </span>
                          )
                        })}
                    </div>
                  )}
                </div>
              )}

              {/* 阶段6 保存动作(成网后浮现) */}
              <AnimatePresence>
                {(phase === 'web' || phase === 'saved') && (
                  <motion.div
                    className="flex flex-wrap items-center justify-center gap-4"
                    initial={reduced ? false : { opacity: 0, y: 12 }}
                    animate={{ opacity: 1, y: 0 }}
                    exit={{ opacity: 0 }}
                    transition={{ duration: 0.5, ease: [0.16, 1, 0.3, 1] }}
                  >
                    <button
                      type="button"
                      onClick={save}
                      disabled={phase === 'saved'}
                      className="inline-flex min-h-[48px] cursor-pointer items-center gap-2 rounded-full px-7 font-medium transition-colors disabled:opacity-60"
                      style={{ background: 'var(--color-brand)', color: '#fff' }}
                      onMouseEnter={(e) => {
                        if (phase !== 'saved') e.currentTarget.style.background = 'var(--color-brandh)'
                      }}
                      onMouseLeave={(e) => (e.currentTarget.style.background = 'var(--color-brand)')}
                    >
                      <FloppyDisk size={18} weight="bold" />
                      {phase === 'saved' ? '已保存,正在进入…' : '保存我的雷达'}
                      {phase !== 'saved' && <ArrowRight size={16} weight="bold" />}
                    </button>
                    <button
                      type="button"
                      onClick={reset}
                      className="inline-flex min-h-[44px] cursor-pointer items-center gap-1.5 px-4 text-[14px]"
                      style={{ color: 'rgba(255,255,255,.6)' }}
                    >
                      <ArrowCounterClockwise size={15} weight="bold" />
                      重新输入
                    </button>
                  </motion.div>
                )}
              </AnimatePresence>
            </motion.section>
          )}
        </AnimatePresence>
      </main>
    </div>
  )
}
