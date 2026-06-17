/* 关键词情报网络的纯数据/布局核心:句子分析结果合并 → 圈结构图 → 逐圈可读性适配的像素布局。
 * 与 React/DOM 解耦,便于复用与类型检查。圈数由后端 LLM 决定(AIGroup.rings 变长)。 */

export type RootKind = 'product' | 'region'

export interface AIGroup {
  root: string
  kind: RootKind            // product=品类根(中性) / region=地区根(按市场染色)
  rings: string[][]
  blindspots: string[]
  countryCodes?: string[]   // region 根: ISO2 码
}
export interface AIData {
  roots: string[]
  groups: AIGroup[]
}

export type NodeKind = 'root' | 'word' | 'blind'
export interface GraphNode {
  id: string
  label: string
  kind: NodeKind
  ring: number
  root: string
  rootIndex: number
  parentId: string | null
  groupKind: RootKind       // 该节点所属 group 的 product/region
  market: string            // region 类:所属市场(=地区根 label);product 类:''
}
export interface GraphEdge {
  from: string
  to: string
  ring: number
  strength: number      // 1(弱)~3(强):内圈强、外圈弱
}
export interface Graph {
  nodes: GraphNode[]
  edges: GraphEdge[]
  roots: string[]
  mainRoot: string
  maxRing: number
}

/** 多句分析结果合并:根词去重(先出现保留)、同名根逐圈 union、盲点并集。无上限。 */
export function mergeAnalyses(list: (AIData | null | undefined)[]): AIData {
  const roots: string[] = []
  const byRoot = new Map<string, AIGroup>()
  const ensure = (root: string) => {
    if (!byRoot.has(root)) {
      byRoot.set(root, { root, kind: 'product', rings: [], blindspots: [], countryCodes: [] })
      roots.push(root)
    }
    return byRoot.get(root) as AIGroup
  }
  for (const d of list) {
    if (!d) continue
    for (const g of d.groups || []) {
      const root = (g.root || '').trim()
      if (!root) continue
      const acc = ensure(root)
      if (g.kind === 'region') acc.kind = 'region'
      const codes = acc.countryCodes as string[]
      for (const c of g.countryCodes || []) {
        if (c && !codes.includes(c)) codes.push(c)
      }
      ;(g.rings || []).forEach((ring, k) => {
        if (!acc.rings[k]) acc.rings[k] = []
        for (const w of ring || []) {
          const t = (w || '').trim()
          if (t && !acc.rings[k].includes(t)) acc.rings[k].push(t)
        }
      })
      for (const b of g.blindspots || []) {
        const t = (b || '').trim()
        if (t && !acc.blindspots.includes(t)) acc.blindspots.push(t)
      }
    }
    for (const r of d.roots || []) {
      const t = (r || '').trim()
      if (t) ensure(t)
    }
  }
  const groups = roots.map((r) => byRoot.get(r) as AIGroup)
  return { roots, groups }
}

/** 由合并后的 AIData 建圈结构图。每圈节点挂到上一层(round-robin),根之间相邻弱连。 */
export function buildGraph(data: AIData): Graph {
  const nodes: GraphNode[] = []
  const edges: GraphEdge[] = []
  const seen = new Set<string>()
  const groups = data.groups || []
  const add = (
    label: string, kind: NodeKind, ring: number, root: string, rootIndex: number, parentId: string | null,
    groupKind: RootKind, market: string,
  ): string | null => {
    const id = `${root}#${ring}#${label}`
    if (seen.has(id)) return null
    seen.add(id)
    nodes.push({ id, label, kind, ring, root, rootIndex, parentId, groupKind, market })
    return id
  }
  let maxRing = 0
  groups.forEach((g, idx) => {
    const blind = new Set(g.blindspots || [])
    const market = g.kind === 'region' ? g.root : ''
    const rootId = add(g.root, 'root', 0, g.root, idx, null, g.kind, market)
    let prevLayer: string[] = rootId ? [rootId] : []
    ;(g.rings || []).forEach((ring, ri) => {
      const ringIndex = ri + 1
      maxRing = Math.max(maxRing, ringIndex)
      const thisLayer: string[] = []
      ;(ring || []).forEach((label, wi) => {
        const nodeKind: NodeKind = blind.has(label) ? 'blind' : 'word'
        const anchor = prevLayer.length ? prevLayer[wi % prevLayer.length] : rootId
        const id = add(label, nodeKind, ringIndex, g.root, idx, anchor, g.kind, market)
        if (id && anchor) {
          thisLayer.push(id)
          edges.push({ from: anchor, to: id, ring: ringIndex, strength: Math.max(1, 4 - ringIndex) })
        }
      })
      if (thisLayer.length) prevLayer = thisLayer
    })
  })
  const rootIds = nodes.filter((n) => n.kind === 'root').map((n) => n.id)
  for (let k = 0; k < rootIds.length - 1; k += 1) {
    edges.push({ from: rootIds[k], to: rootIds[k + 1], ring: 0, strength: 1 })
  }
  return { nodes, edges, roots: groups.map((g) => g.root), mainRoot: data.roots[0] || groups[0]?.root || '关键词', maxRing }
}

export interface PlacedNode {
  node: GraphNode
  x: number
  y: number
  originX: number   // 发射源(父节点位置)
  originY: number
  fontSize: number
  radius: number
  angle: number
}

// ---- 零重叠布局常量 ----
const GAP_H = 14   // 同圈相邻 chip 切向边到边最小空隙(px)
const GAP_V = 12   // 相邻圈 chip 径向边到边最小空隙(px)
const CHIP_H = 44  // chip 高(min-h-[44px] 强制,与字号无关)
const HALF_H = CHIP_H / 2
const SECTOR_FILL = 0.82  // 多根时每扇区占满比例(留缝防跨扇区相撞)
const MARGIN = 28
const PAD_R = 1

function ringFont(k: number): number {
  return k === 0 ? 13.5 : Math.max(11, 13 - (k - 1) * 0.6)
}

/** 标签像素宽估算:CJK/全角 1.0×fs,空格 0.3×fs,ASCII 0.6×fs,其它保守 1.0×fs。 */
function textWidth(label: string, fs: number): number {
  let w = 0
  for (const ch of label) {
    const c = ch.codePointAt(0) || 0
    if ((c >= 0x2e80 && c <= 0x9fff) || (c >= 0xf900 && c <= 0xfaff) || (c >= 0x3000 && c <= 0x303f) || (c >= 0xff00 && c <= 0xffef)) w += fs
    else if (ch === ' ') w += 0.3 * fs
    else if (c < 0x7f) w += 0.6 * fs
    else w += fs
  }
  return w
}

/** chip 宽:px-3.5 左右各 14 + 文本 +(盲点 6px 圆点 + gap-1.5 6px)。 */
function chipWidth(n: GraphNode): number {
  return 28 + textWidth(n.label, ringFont(n.ring)) + (n.kind === 'blind' ? 12 : 0)
}

export interface LayoutResult {
  nodes: PlacedNode[]
  width: number
  height: number
}

/** 零重叠像素布局(精确弦长打包):
 * 同圈相邻中心夹角 = 2·asin((halfWi+halfWj+gapH)/2R) → 切向边到边恰为 gapH;
 * 跨圈半径差强制 ≥ chipH+gapV;多根扇区留缝 + 内圈半径下界保证跨扇区不撞。
 * 拥挤时只放大半径/画布(side 由布局反推),绝不压间距/缩字/裁剪。确定性 O(N)。 */
export function layoutGraph(graph: Graph): LayoutResult {
  const TWO_PI = Math.PI * 2
  const rootCount = graph.roots.length || 1
  const maxRing = Math.max(1, graph.maxRing)
  const periodic = rootCount === 1
  const sectorSpan = periodic ? TWO_PI : (TWO_PI / rootCount) * SECTOR_FILL
  const gapAng = periodic ? 0 : (TWO_PI / rootCount) * (1 - SECTOR_FILL)
  const baseAngle = (idx: number) => (periodic ? -Math.PI / 2 : idx * (TWO_PI / rootCount) - Math.PI / 2)
  const avail = sectorSpan
  const clamp01 = (v: number) => Math.min(1, Math.max(0, v))

  const halfW = new Map<string, number>()
  graph.nodes.forEach((n) => halfW.set(n.id, chipWidth(n) / 2))
  const hw = (id: string) => halfW.get(id) || 14

  const halfAng = (id: string, r: number) => Math.asin(clamp01(hw(id) / r))
  const pairAng = (a: string, b: string, r: number) => 2 * Math.asin(clamp01((hw(a) + hw(b) + GAP_H) / (2 * r)))
  const adjSum = (list: GraphNode[], r: number, wrap: boolean) => {
    let s = 0
    for (let i = 0; i + 1 < list.length; i += 1) s += pairAng(list[i].id, list[i + 1].id, r)
    if (wrap && list.length > 1) s += pairAng(list[list.length - 1].id, list[0].id, r)
    return s
  }
  // 节点占用总角(含首尾半宽);periodic 用环绕相邻夹角和
  const neededSpan = (list: GraphNode[], r: number) => {
    if (!list.length) return 0
    if (periodic) return adjSum(list, r, true)
    return halfAng(list[0].id, r) + adjSum(list, r, false) + halfAng(list[list.length - 1].id, r)
  }

  const buckets = new Map<string, GraphNode[]>()
  graph.nodes.forEach((n) => {
    if (n.kind === 'root') return
    const key = `${n.rootIndex}|${n.ring}`
    if (!buckets.has(key)) buckets.set(key, [])
    ;(buckets.get(key) as GraphNode[]).push(n)
  })

  // 多根:内圈半径,保证 root chip 自身不叠
  let innerR0 = 0
  if (!periodic) {
    let maxRootW = 0
    graph.nodes.forEach((n) => { if (n.kind === 'root') maxRootW = Math.max(maxRootW, chipWidth(n)) })
    innerR0 = Math.max(64, (maxRootW + GAP_H) / (2 * Math.sin(Math.PI / rootCount)))
  }

  // 每圈所需最小半径:同圈占用 ≤ 扇区角 + 跨扇区下界 + 美观基线
  const Rwant: number[] = [innerR0]
  for (let k = 1; k <= maxRing; k += 1) {
    let Rcap = 64
    let ringMaxHalfW = 0
    buckets.forEach((list, key) => {
      if (Number(key.split('|')[1]) !== k) return
      list.forEach((n) => { ringMaxHalfW = Math.max(ringMaxHalfW, hw(n.id)) })
      let r = Math.max(64, ringMaxHalfW / Math.sin(Math.min(Math.PI / 2, avail / 2)))
      for (let it = 0; it < 8; it += 1) {
        const need = neededSpan(list, r)
        if (need <= avail) break
        r *= Math.max(1.02, need / avail)
      }
      Rcap = Math.max(Rcap, r)
    })
    let crossR = 64
    if (!periodic && ringMaxHalfW > 0) crossR = (ringMaxHalfW * 2 + GAP_H) / (2 * Math.sin(gapAng / 2))
    Rwant[k] = Math.max(Rcap, crossR, innerR0 + k * 96)
  }

  // 强制圈间半径差 ≥ chipH+gapV,单调累加
  const minRingGap = HALF_H * 2 + GAP_V // 56
  const R: number[] = [innerR0]
  for (let k = 1; k <= maxRing; k += 1) R[k] = Math.max(Rwant[k], R[k - 1] + minRingGap) + PAD_R

  // 极坐标初值(圆心 0,0),暂存到 pts;再做碰撞松弛
  interface Pt { node: GraphNode; x: number; y: number; fs: number; r: number; angle: number; hw: number }
  const pts: Pt[] = []
  const ptById = new Map<string, Pt>()
  const push = (nn: GraphNode, px: number, py: number, fs: number, r: number, angle: number) => {
    const p: Pt = { node: nn, x: px, y: py, fs, r, angle, hw: hw(nn.id) }
    pts.push(p); ptById.set(nn.id, p)
  }

  graph.nodes.filter((n) => n.kind === 'root').forEach((n) => {
    const ang = baseAngle(n.rootIndex)
    push(n, periodic ? 0 : innerR0 * Math.cos(ang), periodic ? 0 : innerR0 * Math.sin(ang), ringFont(0), innerR0, ang)
  })

  Array.from(buckets.keys())
    .sort((a, b) => Number(a.split('|')[1]) - Number(b.split('|')[1]))
    .forEach((key) => {
      const list = buckets.get(key) as GraphNode[]
      const rootIndex = Number(key.split('|')[0])
      const k = Number(key.split('|')[1])
      const r = R[k]
      const center = baseAngle(rootIndex)
      let theta = periodic
        ? -Math.PI / 2 + halfAng(list[0].id, r)
        : center - neededSpan(list, r) / 2 + halfAng(list[0].id, r)
      list.forEach((n, i) => {
        push(n, r * Math.cos(theta), r * Math.sin(theta), ringFont(k), r, theta)
        if (i + 1 < list.length) theta += pairAng(n.id, list[i + 1].id, r)
      })
    })

  // ---- 确定性 AABB 碰撞松弛 ----
  // chip 是轴对齐矩形(宽 2*hw,高 44),纯极坐标间距对其无法保证不叠(3/9 点钟方向宽沿径向)。
  // 故对真实盒做迭代分离:重叠(含 gap)时沿【最小穿透轴】把两者各推开一半。只分离不回拉 → 单调扩张,必收敛到零重叠。
  const reqY = HALF_H * 2 + GAP_V // y 向所需中心间距(高恒 44)= 56
  const m = pts.length
  for (let iter = 0; iter < 800; iter += 1) {
    let moved = false
    for (let i = 0; i < m; i += 1) {
      for (let j = i + 1; j < m; j += 1) {
        const a = pts[i], b = pts[j]
        let dx = b.x - a.x
        let dy = b.y - a.y
        const ox = (a.hw + b.hw + GAP_H) - Math.abs(dx)
        const oy = reqY - Math.abs(dy)
        if (ox > 0 && oy > 0) {
          moved = true
          if (ox <= oy) {
            if (dx === 0) dx = (i + j) % 2 === 0 ? 1 : -1
            const s = (ox / 2) * Math.sign(dx)
            a.x -= s; b.x += s
          } else {
            if (dy === 0) dy = (i + j) % 2 === 0 ? 1 : -1
            const s = (oy / 2) * Math.sign(dy)
            a.y -= s; b.y += s
          }
        }
      }
    }
    if (!moved) break
  }

  // 反推画布(正方形,圆心居中)+ 平移 + 发射源取父节点最终坐标
  let extent = 0
  pts.forEach((p) => { extent = Math.max(extent, Math.abs(p.x) + p.hw, Math.abs(p.y) + HALF_H) })
  const side = 2 * (extent + MARGIN)
  const c = side / 2
  const nodes: PlacedNode[] = pts.map((p) => {
    const parent = p.node.parentId ? ptById.get(p.node.parentId) : undefined
    return {
      node: p.node,
      x: p.x + c,
      y: p.y + c,
      originX: (parent ? parent.x : p.x) + c,
      originY: (parent ? parent.y : p.y) + c,
      fontSize: p.fs,
      radius: p.r,
      angle: p.angle,
    }
  })
  return { nodes, width: side, height: side }
}

/** 关联度 → 虚线疏密(沿用旧映射):越强越密。 */
export function dashFor(strength: number): string {
  if (strength >= 3) return '8 3'
  if (strength === 2) return '5 6'
  return '2 9'
}

/** 图中所有市场(=region 根 label),稳定排序,供图例与配色。 */
export function marketsOf(graph: Graph): string[] {
  const set: string[] = []
  for (const n of graph.nodes) {
    if (n.groupKind === 'region' && n.market && !set.includes(n.market)) set.push(n.market)
  }
  return set
}

/** 市场 → HSL 色相(确定性,按市场在列表中的次序分配)。product 节点不取此色。 */
export function marketColor(market: string, markets: string[]): string {
  const i = Math.max(0, markets.indexOf(market))
  const hue = (40 + i * 67) % 360
  return `hsl(${hue} 70% 55%)`
}
