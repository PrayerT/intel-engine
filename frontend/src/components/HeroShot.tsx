import { useEffect, useRef, useState } from 'react'
import {
  motion,
  useMotionTemplate,
  useMotionValue,
  useReducedMotion,
  useSpring,
  useTransform,
  type MotionValue,
} from 'motion/react'
import { TrustMeter } from './TrustMeter'
import { INTEL } from '../data/demo'
import { TIER } from '../lib/tier'
import type { Intel } from '../types'

/* 取 3 张情报卡:最前一张做主角 + 两张景深后置。 */
const STACK: Intel[] = INTEL.slice(0, 3)
const FRONT: Intel = STACK[0]

/* 景深参数(由前到后):后置卡渐缩、虚化、压暗、上移右移,制造层叠纵深。 */
const DEPTH: ReadonlyArray<{
  z: number
  x: number
  y: number
  scale: number
  blur: number
  dim: number
}> = [
  { z: 0, x: 0, y: 0, scale: 1, blur: 0, dim: 0 },
  { z: -130, x: 30, y: -26, scale: 0.94, blur: 2.5, dim: 0.45 },
  { z: -260, x: 56, y: -50, scale: 0.88, blur: 5, dim: 0.68 },
]

/* 前景卡底部的 Viridian 柱状 spark(纯形,补"真实仪表盘"质感);第 4 根高亮。 */
const SPARK = [40, 64, 46, 82, 54, 72, 50]
const SPARK_HI = 3

/** 倾斜可用性:仅精细指针(鼠标)且非 reduced-motion 时启用;触摸/降级退回静态。 */
function useTiltEnabled(reduced: boolean | null): boolean {
  const [fine, setFine] = useState(false)
  useEffect(() => {
    const mq = window.matchMedia('(hover: hover) and (pointer: fine)')
    const sync = () => setFine(mq.matches)
    sync()
    mq.addEventListener('change', sync)
    return () => mq.removeEventListener('change', sync)
  }, [])
  return fine && !reduced
}

/** 一张景深情报卡。后置卡缩小、虚化、压暗,不读文字——只留"形"。 */
function DepthCard({
  item,
  idx,
  glareBg,
  glareOpacity,
}: {
  item: Intel
  idx: number
  glareBg?: MotionValue<string>
  glareOpacity?: MotionValue<number>
}) {
  const d = DEPTH[idx]
  const isFront = idx === 0
  const { color } = TIER[item.tier]
  return (
    <div
      className="absolute inset-0 rounded-[18px] bg-surface overflow-hidden text-ink"
      style={{
        transform: `translate3d(${d.x}px, ${d.y}px, ${d.z}px) scale(${d.scale})`,
        transformStyle: 'preserve-3d',
        filter: d.blur ? `blur(${d.blur}px)` : undefined,
        boxShadow: isFront ? 'rgba(0,0,0,.44) 0 30px 80px' : 'rgba(0,0,0,.30) 0 18px 50px',
        zIndex: 10 - idx,
      }}
    >
      {/* 窗口条 */}
      <div className="flex items-center gap-2 px-4 h-9 border-b border-line">
        <span className="flex gap-1.5">
          <span className="w-2 h-2 rounded-full bg-line" />
          <span className="w-2 h-2 rounded-full bg-line" />
          <span className="w-2 h-2 rounded-full bg-line" />
        </span>
        <span className="ml-auto w-1.5 h-1.5 rounded-full bg-brand" />
      </div>

      {/* 卡内"形":可信度槽 + 文本骨架。仅最前一张带 1 行标题 + 柱状 spark。 */}
      <div className="px-4 py-4">
        <div className="mb-3">
          <TrustMeter tier={item.tier} />
        </div>
        {isFront ? (
          <>
            <div className="text-[14px] font-semibold leading-snug text-ink">{item.title}</div>
            <div className="flex items-end gap-1.5 mt-3.5 h-8" aria-hidden>
              {SPARK.map((h, i) => (
                <span
                  key={i}
                  className="flex-1 rounded-[2px] bg-brand"
                  style={{ height: `${h}%`, opacity: i === SPARK_HI ? 0.9 : 0.16 }}
                />
              ))}
            </div>
          </>
        ) : (
          <div className="space-y-2">
            <span className="block h-2.5 rounded-full" style={{ width: '88%', background: color, opacity: 0.18 }} />
            <span className="block h-2.5 rounded-full" style={{ width: '60%', background: color, opacity: 0.12 }} />
          </div>
        )}
      </div>

      {/* 后置卡压暗罩(night token,去 hex),强化"越远越虚"。 */}
      {d.dim > 0 && (
        <span
          className="pointer-events-none absolute inset-0"
          style={{ background: `color-mix(in srgb, var(--color-night) ${Math.round(d.dim * 100)}%, transparent)` }}
          aria-hidden
        />
      )}

      {/* 玻璃高光(仅最前卡,移植自概念A):径向高光跟随指针,hover 显形。 */}
      {isFront && glareBg && glareOpacity && (
        <motion.span
          className="pointer-events-none absolute inset-0"
          style={{ background: glareBg, opacity: glareOpacity }}
          aria-hidden
        />
      )}
    </div>
  )
}

/**
 * 局部放大特写 —— 像放大镜聚焦最前一张卡的可信度槽 ▰▰▰▱。
 * 圆形镜片把可信度槽放大,旁边只留一行短标注(全 hero 唯一的第 2 处文字)。
 */
function FocusLoupe({ item, parallaxY }: { item: Intel; parallaxY: MotionValue<number> }) {
  const { color, label } = TIER[item.tier]
  return (
    <motion.div className="absolute -right-2 bottom-5 flex items-center gap-3" style={{ translateZ: 90, y: parallaxY }}>
      <div
        className="relative grid place-items-center w-[94px] h-[94px] rounded-full bg-surface overflow-hidden"
        style={{ boxShadow: 'rgba(0,0,0,.42) 0 16px 42px' }}
      >
        {/* 放大后的可信度槽 ▰▰▰▱(特写细节) */}
        <span className="flex gap-[5px]" aria-hidden>
          {[1, 2, 3, 4].map((i) => (
            <span
              key={i}
              className="w-[9px] h-[26px] rounded-[3px]"
              style={{ background: i <= item.tier ? color : 'var(--color-line)' }}
            />
          ))}
        </span>
        {/* 镜片高光环 */}
        <span
          className="pointer-events-none absolute inset-0 rounded-full"
          style={{ boxShadow: 'inset 0 0 0 1px rgba(255,255,255,.7), inset 0 8px 18px rgba(255,255,255,.35)' }}
          aria-hidden
        />
      </div>

      {/* 唯一特写标注 */}
      <div className="font-mono text-[11px] leading-tight">
        <span className="block" style={{ color }}>
          {label}信源
        </span>
        <span className="block text-brandd tabular-nums">一手占比 41%</span>
      </div>
    </motion.div>
  )
}

/** Hero 主体:3D 层叠情报卡 + 放大镜特写 + 玻璃高光,鼠标 parallax 让卡堆轻微转动。 */
export function HeroShot() {
  const reduced = useReducedMotion()
  const tiltEnabled = useTiltEnabled(reduced)
  const wrap = useRef<HTMLDivElement>(null)

  // 指针位置归一化到 [-0.5, 0.5] → 弹簧 → 旋转角。禁止 useState 追鼠标。
  const px = useMotionValue(0)
  const py = useMotionValue(0)
  const spring = { stiffness: 120, damping: 18, mass: 0.4 }
  const sx = useSpring(px, spring)
  const sy = useSpring(py, spring)

  const rotateY = useTransform(sx, [-0.5, 0.5], [-11, 11])
  const rotateX = useTransform(sy, [-0.5, 0.5], [7, -7])
  // 放大镜随倾斜反向轻微视差,强化景深。
  const loupeY = useTransform(sy, [-0.5, 0.5], [-9, 9])

  // 玻璃高光:径向中心跟随指针,hover 时显形。
  const glareX = useTransform(sx, [-0.5, 0.5], [22, 78])
  const glareY = useTransform(sy, [-0.5, 0.5], [16, 84])
  const glareOpacity = useMotionValue(0)
  const glareBg = useMotionTemplate`radial-gradient(380px circle at ${glareX}% ${glareY}%, rgba(255,255,255,.18), rgba(255,255,255,0) 55%)`

  function onMove(e: React.PointerEvent<HTMLDivElement>) {
    if (!tiltEnabled || !wrap.current) return
    const r = wrap.current.getBoundingClientRect()
    px.set((e.clientX - r.left) / r.width - 0.5)
    py.set((e.clientY - r.top) / r.height - 0.5)
  }
  function onEnter() {
    if (tiltEnabled) glareOpacity.set(1)
  }
  function onLeave() {
    px.set(0)
    py.set(0)
    glareOpacity.set(0)
  }

  return (
    <div
      ref={wrap}
      onPointerMove={onMove}
      onPointerEnter={onEnter}
      onPointerLeave={onLeave}
      className="hero-shot w-full max-w-[460px] mx-auto select-none"
      style={{ perspective: 1100 }}
    >
      <motion.div
        className="relative h-[300px]"
        style={{
          transformStyle: 'preserve-3d',
          rotateX: tiltEnabled ? rotateX : 0,
          rotateY: tiltEnabled ? rotateY : 0,
        }}
      >
        {/* 由后向前渲染,最前一张承载标题、柱状 spark、高光与放大镜锚点。 */}
        {[2, 1, 0].map((idx) => (
          <DepthCard
            key={STACK[idx].id}
            item={STACK[idx]}
            idx={idx}
            glareBg={idx === 0 ? glareBg : undefined}
            glareOpacity={idx === 0 ? glareOpacity : undefined}
          />
        ))}
        <FocusLoupe item={FRONT} parallaxY={loupeY} />
      </motion.div>
    </div>
  )
}
