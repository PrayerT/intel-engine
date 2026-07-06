#!/usr/bin/env python3
"""增量决策分析 worker: 替代 web._enrich_paid 的进程内懒加载, 改为扫描驱动的批处理化生成。

生成层不设付费门禁(免费/付费订阅都生成; 付费门禁保留在 web.py 展示层)。
    扫描 sub_items 中【尚无 sub_item_analysis 行】的 (sub, item) -> 逐条 ensure_summary(补中文摘要)
    -> build_item_analysis(per-用户 so_what/象限, 已按 50 条批处理) -> 按订阅去抖刷新 correlate/timeline。
幂等: build_item_analysis 只补缺行, 二次运行无新条目即跳过。
重试: 失败(摘要抓不到/LLM 返回空)不写行 -> 下轮扫描仍命中 -> 自动补跑, 不丢条目。
防锁: 所有写连接走 engine._harden(WAL + 30s busy_timeout), 与 ingest_daemon 并发写 subs.db/radar.db 兼容。
"""
import os, sys, sqlite3
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from engine import _harden, ensure_summary
import analysis

BASE = os.path.dirname(os.path.abspath(__file__))
SUBS = os.path.join(BASE, "subs.db")
RADAR = os.path.join(BASE, "radar.db")


def _subs_conn():
    return _harden(sqlite3.connect(SUBS, timeout=30))


def _radar_conn():
    return _harden(sqlite3.connect(RADAR, timeout=30))


def pending_subs(limit=None):
    """返回有待分析条目的订阅: [(sub_id, topic, [pending_item_ids])], 按最近匹配优先。
    待分析 = 已在 sub_items 但尚无 sub_item_analysis 行的 (sub, item)。limit 限制【订阅数】(分批)。"""
    c = _subs_conn()
    try:
        c.execute(analysis.ITEM_ANALYSIS_SCHEMA)     # 表可能尚未建(懒加载从未跑过) -> 先建, 否则 JOIN 报错
        c.commit()
        rows = c.execute(
            "SELECT s.sub_id, s.query_text, si.item_id "
            "FROM sub_items si "
            "JOIN subs s ON s.sub_id=si.sub_id AND s.channel='email' "
            "LEFT JOIN sub_item_analysis sia ON sia.sub_id=si.sub_id AND sia.item_id=si.item_id "
            "WHERE sia.item_id IS NULL "
            "ORDER BY si.ts DESC").fetchall()
    finally:
        c.close()
    grouped = {}                                     # 保序分组(rows 已按 ts DESC), 每订阅聚合其待办条目
    order = []
    for sub_id, topic, iid in rows:
        if sub_id not in grouped:
            grouped[sub_id] = {"topic": topic or "", "items": []}
            order.append(sub_id)
        grouped[sub_id]["items"].append(iid)
    if limit is not None:
        order = order[:limit]
    return [(sid, grouped[sid]["topic"], grouped[sid]["items"]) for sid in order]


def run(limit=None, refresh_analysis=True):
    """对有待办的订阅逐个: 补摘要 -> per-item 分析 -> 去抖刷新关联/时间轴。
    limit: 本轮最多处理的订阅数(daemon 控量, backfill 分批); None=全部。
    refresh_analysis: 该订阅本轮新增了 per-item 行时, 强制重算 correlate/timeline 合并新情报。
    返回统计 dict; 单订阅异常被吞并留待下轮重试(不中断整批)。"""
    subs = pending_subs(limit)
    stats = {"subs": 0, "items": 0, "analyzed": 0, "refreshed": 0}
    for sub_id, topic, pend in subs:
        try:
            before = len(analysis.get_item_analysis(sub_id))
            conn = _radar_conn()                     # ensure_summary 写 radar.db(补中文摘要), 需硬化写连接
            try:
                for iid in pend:
                    try:
                        ensure_summary(conn, iid)
                        stats["items"] += 1
                    except Exception:
                        pass                         # 单条摘要失败 -> 该条无 summary, build 自动跳过, 下轮重试
            finally:
                conn.close()
            analysis.build_item_analysis(sub_id)     # per-用户 so_what/象限(增量, 只补有摘要且缺行的条目)
            after = len(analysis.get_item_analysis(sub_id))
            stats["analyzed"] += max(0, after - before)
            if refresh_analysis and after > before:  # 去抖: 仅在确有新 per-item 行时才刷新关联/时间轴
                try:
                    analysis.build(sub_id, topic, refresh=True)
                    stats["refreshed"] += 1
                except Exception:
                    pass                             # 关联/时间轴失败保留旧缓存(build 内 _save 仅成功才写)
            stats["subs"] += 1
        except Exception as e:
            print(f"[analysis_worker] sub {sub_id} err: {e}")
    return stats


if __name__ == "__main__":
    print("[analysis_worker]", run())
