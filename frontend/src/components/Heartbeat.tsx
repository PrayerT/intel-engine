import { useState } from 'react'
import { Bell } from '@phosphor-icons/react'

type HeartbeatData = { lastCrawl: string; next: string; official: number; authoritative: number; newCount: number }

/** 监测心跳条 —— 让「持续监测」可见。 */
export function Heartbeat({ data }: { data?: HeartbeatData }) {
  const [read, setRead] = useState(false)
  if (!data) {
    return (
      <div
        className="flex items-center gap-3.5 flex-wrap rounded-[10px] border border-line px-3.5 py-2.5 text-[12.5px] text-muted mb-[22px]"
        style={{ background: 'rgba(23,107,92,.05)' }}
      >
        <span className="w-[7px] h-[7px] rounded-full bg-brand pulse-dot" />
        <b className="text-ink font-semibold">监测中</b>
      </div>
    )
  }
  return (
    <div
      className="flex items-center gap-3.5 flex-wrap rounded-[10px] border border-line px-3.5 py-2.5 text-[12.5px] text-muted mb-[22px]"
      style={{ background: 'rgba(23,107,92,.05)' }}
    >
      <span className="w-[7px] h-[7px] rounded-full bg-brand pulse-dot" />
      <b className="text-ink font-semibold">监测中</b>
      <span className="text-faint">·</span> 上次复爬 <span className="font-mono tabular-nums">{data.lastCrawl}</span>
      <span className="text-faint">·</span> 下次复爬 ~<span className="font-mono tabular-nums">{data.next}</span>
      <span className="text-faint">·</span> 信源 官方 <span className="font-mono">{data.official}</span> · 权威{' '}
      <span className="font-mono">{data.authoritative}</span>
      {!read && data.newCount > 0 && (
        <span className="ml-auto flex items-center gap-2.5 text-amber font-medium">
          <Bell size={14} weight="fill" /> 自上次新增 <span className="font-mono tabular-nums">{data.newCount}</span> 条
          <button
            onClick={() => setRead(true)}
            className="text-[11px] text-muted border border-line bg-surface rounded-[6px] px-2 py-0.5 cursor-pointer hover:text-ink"
          >
            标记已读
          </button>
        </span>
      )}
    </div>
  )
}
