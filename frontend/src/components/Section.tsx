import type { ReactNode } from 'react'

type Tone = 'mist' | 'night' | 'surface'

/** 全宽底色块 —— 苹果单色电影节奏的基本单元。底色通铺全宽,内容容器内居中。 */
export function Section({
  tone = 'mist',
  id,
  className = '',
  children,
}: {
  tone?: Tone
  id?: string
  className?: string
  children: ReactNode
}) {
  const bg =
    tone === 'night'
      ? 'bg-night text-white'
      : tone === 'surface'
        ? 'bg-surface text-ink'
        : 'bg-mist text-ink'
  return (
    <section id={id} className={`w-full ${bg}`}>
      <div className={`max-w-[1120px] mx-auto px-6 py-[clamp(80px,12vh,140px)] ${className}`}>
        {children}
      </div>
    </section>
  )
}
