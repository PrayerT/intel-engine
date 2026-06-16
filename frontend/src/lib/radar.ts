/* 关键词情报网络的纯数据/布局核心:句子分析结果合并 → 圈结构图 → 逐圈可读性适配的像素布局。
 * 与 React/DOM 解耦,便于复用与类型检查。圈数由后端 LLM 决定(AIGroup.rings 变长)。 */

export interface AIGroup {
  root: string
  rings: string[][]    // 由内到外的若干圈,长度=圈数(LLM 决定)
  blindspots: string[] // rings 中属于盲点的词(amber)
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
  ring: number          // 0=根,1..K
  root: string
  rootIndex: number
  parentId: string | null  // 发射源 / 连线锚点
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
      byRoot.set(root, { root, rings: [], blindspots: [] })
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
  ): string | null => {
    const id = `${root}#${ring}#${label}`
    if (seen.has(id)) return null
    seen.add(id)
    nodes.push({ id, label, kind, ring, root, rootIndex, parentId })
    return id
  }
  let maxRing = 0
  groups.forEach((g, idx) => {
    const blind = new Set(g.blindspots || [])
    const rootId = add(g.root, 'root', 0, g.root, idx, null)
    let prevLayer: string[] = rootId ? [rootId] : []
    ;(g.rings || []).forEach((ring, ri) => {
      const ringIndex = ri + 1
      maxRing = Math.max(maxRing, ringIndex)
      const thisLayer: string[] = []
      ;(ring || []).forEach((label, wi) => {
        const kind: NodeKind = blind.has(label) ? 'blind' : 'word'
        const anchor = prevLayer.length ? prevLayer[wi % prevLayer.length] : rootId
        const id = add(label, kind, ringIndex, g.root, idx, anchor)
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

/** 逐圈可读性适配的像素布局:半径按圈均分;每圈在扇区内按弦长容量均分,超容量折到子半径并缩字号。 */
export function layoutGraph(graph: Graph, dims: { w: number; h: number }): PlacedNode[] {
  const cx = dims.w / 2
  const cy = dims.h / 2
  const maxR = Math.max(120, Math.min(dims.w, dims.h) / 2 - 84)
  const rootCount = graph.roots.length || 1
  const innerR = rootCount <= 1 ? 0 : Math.max(58, maxR * 0.3)
  const maxRing = Math.max(1, graph.maxRing)
  const ringGap = (maxR - innerR) / maxRing
  const ringRadius = (ring: number) => (ring === 0 ? innerR : innerR + ring * ringGap)
  const baseAngle = (idx: number) =>
    rootCount === 1 ? -Math.PI / 2 : (idx / rootCount) * Math.PI * 2 - Math.PI / 2
  const sectorSpan = rootCount === 1 ? Math.PI * 2 : (Math.PI * 2 / rootCount) * 0.82
  const fontForRing = (ring: number) => (ring === 0 ? 13.5 : Math.max(11, 13 - (ring - 1) * 0.6))
  const minChord = 78 // 标签最小占位(px)

  const placed: PlacedNode[] = []
  const rootPos = new Map<number, { x: number; y: number }>()

  graph.nodes
    .filter((n) => n.kind === 'root')
    .forEach((n) => {
      const ang = baseAngle(n.rootIndex)
      const r = ringRadius(0)
      const x = cx + r * Math.cos(ang)
      const y = cy + r * Math.sin(ang)
      rootPos.set(n.rootIndex, { x, y })
      placed.push({ node: n, x, y, originX: x, originY: y, fontSize: fontForRing(0), radius: r, angle: ang })
    })

  // 已放置节点坐标(含根),供子节点查直接父节点作发射源
  const placedById = new Map<string, { x: number; y: number }>()
  rootPos.forEach((pos, idx) => {
    const rid = graph.nodes.find((n) => n.kind === 'root' && n.rootIndex === idx)?.id
    if (rid) placedById.set(rid, pos)
  })

  const byRing = new Map<string, GraphNode[]>()
  graph.nodes
    .filter((n) => n.kind !== 'root')
    .forEach((n) => {
      const key = `${n.rootIndex}|${n.ring}`
      if (!byRing.has(key)) byRing.set(key, [])
      ;(byRing.get(key) as GraphNode[]).push(n)
    })

  // 按 ring 升序处理:父节点(更内圈)先于子节点放置 → 发射源用【直接父节点】坐标
  Array.from(byRing.values())
    .sort((a, b) => a[0].ring - b[0].ring)
    .forEach((listNodes) => {
      const rootIndex = listNodes[0].rootIndex
      const ring = listNodes[0].ring
      const base = baseAngle(rootIndex)
      const r = ringRadius(ring)
      const arc = (rootCount === 1 ? Math.PI * 2 : sectorSpan) * r
      const cap = Math.max(1, Math.floor(arc / minChord))
      const fill = listNodes.length / cap
      listNodes.forEach((n, i) => {
        const overflow = Math.floor(i / cap)
        const rr = r + overflow * ringGap * 0.45
        const idxInLayer = i % cap
        const countInLayer = Math.min(cap, listNodes.length - overflow * cap)
        let ang: number
        if (rootCount === 1) {
          ang = base + (idxInLayer / Math.max(countInLayer, 1)) * Math.PI * 2
        } else {
          const t = countInLayer === 1 ? 0.5 : idxInLayer / (countInLayer - 1)
          ang = base + (t - 0.5) * sectorSpan
        }
        const x = cx + rr * Math.cos(ang)
        const y = cy + rr * Math.sin(ang)
        const fs = Math.max(11, fontForRing(ring) - (fill > 1 ? (fill - 1) * 0.8 : 0))
        const parent = n.parentId ? placedById.get(n.parentId) : undefined
        const origin = parent || rootPos.get(rootIndex) || { x: cx, y: cy }
        placed.push({ node: n, x, y, originX: origin.x, originY: origin.y, fontSize: fs, radius: rr, angle: ang })
        placedById.set(n.id, { x, y })
      })
    })

  return placed
}

/** 关联度 → 虚线疏密(沿用旧映射):越强越密。 */
export function dashFor(strength: number): string {
  if (strength >= 3) return '8 3'
  if (strength === 2) return '5 6'
  return '2 9'
}
