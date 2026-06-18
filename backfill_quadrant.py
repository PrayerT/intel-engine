#!/usr/bin/env python3
"""一次性回填: 给 radar.db 已有条目按【重要 × 紧急】重判艾森豪威尔象限, 幂等 UPDATE tags 的 "象限:" 标签。
- 默认 dry-run: 只统计待回填条数, 不调 LLM、不写库(零成本预览)。
- 加 --write: 对缺象限的条目调 classify_trade(并入式, 复用既有调用) 并落库。
- 幂等: 已带 "象限:" 标签的条目跳过; 只增改 "象限:" 标签, 不动分类/可信度等其他 tag, 也不动别的列。
用法: python3 backfill_quadrant.py            # dry-run
      python3 backfill_quadrant.py --write    # 实际回填
"""
import sys, os, json, sqlite3
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from backends import classify_trade
from pipeline import _quad_tag

BASE = os.path.dirname(os.path.abspath(__file__))
RADAR = os.path.join(BASE, "radar.db")


def backfill(write=False):
    c = sqlite3.connect(RADAR, timeout=30); c.row_factory = sqlite3.Row
    rows = c.execute("SELECT item_id, title, tags, raw FROM items").fetchall()
    total = len(rows); pending = 0; skipped = 0; counts = {}
    for r in rows:
        tags = json.loads(r["tags"]) if r["tags"] else []
        if any(t.startswith("象限:") for t in tags):     # 幂等: 已有象限 -> 跳过
            skipped += 1; continue
        pending += 1
        if not write:                                     # dry-run: 只数, 不调 LLM
            continue
        cls = classify_trade(r["title"] or "", (r["raw"] or "")[:300])
        qtag = _quad_tag(cls)
        counts[qtag] = counts.get(qtag, 0) + 1
        new_tags = [t for t in tags if not t.startswith("象限:")] + [qtag]
        c.execute("UPDATE items SET tags=? WHERE item_id=?",
                  (json.dumps(new_tags, ensure_ascii=False), r["item_id"]))
    if write:
        c.commit()
    c.close()
    mode = "WRITE" if write else "DRY-RUN"
    print(f"[backfill {mode}] 总条目 {total} | 待回填 {pending} | 已有象限跳过 {skipped}")
    for k in sorted(counts):
        print(f"  {k}: {counts[k]}")
    if not write and pending:
        print(f"预览完成。确认无误后执行: python3 backfill_quadrant.py --write")


if __name__ == "__main__":
    backfill(write=("--write" in sys.argv))
