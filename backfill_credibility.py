"""一次性回填: 给 radar.db 已有条目补【可信度:】标签, 让信源分层不再靠读时域名兜底。
- tier 一律以 LLM 分层为准(信源属性, 同域名只判一次): 已知域名查 monitored_sources, 未知域名批量 classify_sources 并落库。
- 默认 dry-run: 只统计待回填条数 / 涉及域名, 不调 LLM、不写库(零成本预览)。
- 加 --write: 实际判 tier 并落库。
- 幂等: 已带 "可信度:" 标签的条目跳过; 只增 "可信度:" 标签, 不动其他 tag/列。
用法: python3 backfill_credibility.py            # dry-run
      python3 backfill_credibility.py --write    # 实际回填
"""
import sys, os, json, sqlite3
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from backends import classify_sources
from pipeline import _dom_of, _TIER_ZH
import sources_store

BASE = os.path.dirname(os.path.abspath(__file__))
RADAR = os.path.join(BASE, "radar.db")
REGION = "墨西哥"          # 产品主地区: classify_sources 据此判 official(墨西哥本地官方)vs authority
_CHUNK = 60               # classify_sources 单次最多吃 60 个域名


def _tiers_for(domains, write):
    """{domain: tier}: 已知查表, 未知(仅 write 时)批量 LLM 判并落库。"""
    known = dict(sources_store.tiers_by_domain(domains))
    unknown = [d for d in domains if d not in known]
    if write and unknown:
        new_sources = []
        for i in range(0, len(unknown), _CHUNK):
            batch = unknown[i:i + _CHUNK]
            try:
                cls = classify_sources([{"domain": d, "title": "", "snippet": ""} for d in batch], REGION) or {}
            except Exception:
                cls = {}
            for d in batch:
                info = cls.get(d) or {}
                tier = info.get("tier") or "self"
                known[d] = tier
                new_sources.append({"domain": d, "name": info.get("name") or d, "tier": tier, "rss_url": "", "alive": True})
        if new_sources:
            try:
                sources_store.upsert_sources(new_sources, REGION)
            except Exception as e:
                print(f"  upsert_sources 失败: {e}")
    return known


def backfill(write=False):
    c = sqlite3.connect(RADAR, timeout=30); c.row_factory = sqlite3.Row
    rows = c.execute("SELECT item_id, source_url, tags FROM items").fetchall()
    total = len(rows); skipped = 0
    pending = []                                          # [(item_id, tags_list, domain)]
    for r in rows:
        tags = json.loads(r["tags"]) if r["tags"] else []
        if any(t.startswith("可信度:") for t in tags):     # 幂等: 已有可信度 -> 跳过
            skipped += 1; continue
        dom = _dom_of(r["source_url"])
        if not dom:
            continue
        pending.append((r["item_id"], tags, dom))
    domains = sorted({d for _, _, d in pending})
    print(f"[backfill {'WRITE' if write else 'DRY-RUN'}] 总条目 {total} | 已有可信度跳过 {skipped} | 待回填 {len(pending)} | 涉及域名 {len(domains)}")
    if not write:
        print("预览完成。确认无误后执行: python3 backfill_credibility.py --write")
        c.close(); return
    tiers = _tiers_for(domains, write=True)
    counts = {}; wrote = 0
    for iid, tags, dom in pending:
        tier_zh = _TIER_ZH.get(tiers.get(dom, ""), "")
        if not tier_zh:
            continue
        new_tags = tags + ["可信度:" + tier_zh]
        c.execute("UPDATE items SET tags=? WHERE item_id=?", (json.dumps(new_tags, ensure_ascii=False), iid))
        counts[tier_zh] = counts.get(tier_zh, 0) + 1; wrote += 1
    c.commit(); c.close()
    print(f"  已回填 {wrote} 条:")
    for k in sorted(counts):
        print(f"    可信度:{k}: {counts[k]}")


if __name__ == "__main__":
    backfill(write=("--write" in sys.argv))
