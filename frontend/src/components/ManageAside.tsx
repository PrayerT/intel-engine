export function ManageAside() {
  return (
    <aside>
      <div className="bg-surface border border-line rounded-[12px] p-4 sticky top-[74px]">
        <h4 className="font-disp text-[13px] font-semibold mb-3">调整 / 重抓关键词</h4>
        <div className="mb-[11px]">
          <label className="block text-[11.5px] text-muted mb-1">国家 / 地区</label>
          <select className="w-full px-2.5 py-2 border border-line rounded-[10px] bg-canvas text-ink focus:outline-none focus:border-brand">
            <option>墨西哥</option>
            <option>巴西</option>
            <option>智利</option>
          </select>
        </div>
        <div className="mb-[11px]">
          <label className="block text-[11.5px] text-muted mb-1">关键词</label>
          <input
            defaultValue="鞋类 关税 进口"
            className="w-full px-2.5 py-2 border border-line rounded-[10px] bg-canvas text-ink focus:outline-none focus:border-brand"
          />
        </div>
        <button className="w-full font-semibold py-2.5 border border-line bg-surface text-ink rounded-[10px] cursor-pointer active:translate-y-px hover:border-brand">
          更新并重抓
        </button>
        <p className="text-[11px] text-faint mt-2.5 leading-relaxed">
          更新后将重新脑暴检索词、按可信度分层查找信源,并回填历史 + 重启实时监测。约 1–2 分钟。
        </p>
      </div>
    </aside>
  )
}
