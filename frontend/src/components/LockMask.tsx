import { type ReactNode } from 'react'
import { Lock } from '@phosphor-icons/react'
import { useNavigate } from 'react-router-dom'
import { PRICE } from '../data/site'

/** 打码样品蒙层:真内容 blur + 解锁浮层(含价)。 */
export function LockMask({ children, title }: { children: ReactNode; title: string }) {
  const nav = useNavigate()
  return (
    <div className="relative overflow-hidden rounded-[12px]">
      <div className="blur-[5px] opacity-70 pointer-events-none select-none" aria-hidden>
        {children}
      </div>
      <div className="absolute inset-0 flex items-center justify-center" style={{ background: 'rgba(244,247,246,.5)' }}>
        <div className="bg-surface border border-line rounded-[12px] px-5 py-4 text-center" style={{ boxShadow: '0 6px 22px rgba(19,33,30,.12)' }}>
          <Lock size={20} className="text-brand mx-auto mb-1.5" />
          <div className="text-[13px] font-semibold mb-1">{title}</div>
          <div className="font-mono text-[12px] text-muted mb-2.5 tabular-nums">¥{PRICE.monthly}/月 解锁</div>
          <button
            onClick={() => nav('/upgrade')}
            className="bg-brand text-white text-[12px] font-semibold rounded-[8px] px-4 py-1.5 cursor-pointer active:translate-y-px"
          >
            升级专业版
          </button>
        </div>
      </div>
    </div>
  )
}
