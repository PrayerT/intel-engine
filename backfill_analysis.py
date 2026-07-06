#!/usr/bin/env python3
"""一次性回补: 给历史 sub_items 中缺 per-用户决策分析(so_what/象限)的 (订阅×情报)补齐, 并刷新关联/时间轴。
复用 analysis_worker.run(与实时 daemon 同一套增量逻辑, 幂等 + 失败可重跑)。
- 默认 dry-run: 只统计待回补订阅/条目数, 不调 LLM、不写库(零成本预览)。
- 加 --write: 实际调用 ensure_summary + interpret_items 并落库(耗 LLM)。
- --limit N: 每批最多处理 N 个订阅(分批控成本; 反复运行直到 dry-run 归零)。
用法: python3 backfill_analysis.py                 # dry-run 预览
      python3 backfill_analysis.py --write --limit 10   # 回补 10 个订阅
!! 生产禁止在本任务中执行, 仅提供入口 !!
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import analysis_worker


def _limit_arg(argv):
    if "--limit" in argv:
        i = argv.index("--limit")
        if i + 1 < len(argv):
            try:
                return int(argv[i + 1])
            except ValueError:
                pass
    return None


def main(argv):
    write = "--write" in argv
    limit = _limit_arg(argv)
    pend = analysis_worker.pending_subs(limit)
    total_items = sum(len(iids) for _, _, iids in pend)
    if not write:
        # dry-run: 不扫全量(pending_subs 已按 limit 截), 展示本批规模
        allp = analysis_worker.pending_subs()
        print(f"[backfill_analysis DRY-RUN] 待回补订阅 {len(allp)} (本批取 {len(pend)}) | 本批待补条目 {total_items}")
        if allp:
            print("确认后执行: python3 backfill_analysis.py --write --limit N")
        return
    print(f"[backfill_analysis WRITE] 处理订阅 {len(pend)} | 待补条目 {total_items} ……")
    st = analysis_worker.run(limit=limit)
    print(f"[backfill_analysis WRITE] 完成: 订阅 {st['subs']} / 新增分析 {st['analyzed']} 条 / 刷新关联时间轴 {st['refreshed']}")
    rest = analysis_worker.pending_subs()
    if rest:
        print(f"仍有 {len(rest)} 个订阅待回补(失败重试或超出 limit), 可再次运行本命令。")


if __name__ == "__main__":
    main(sys.argv)
