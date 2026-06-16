#!/usr/bin/env python3
"""历史回溯抓取(DOF 官方公报): 按日期范围逐日翻历史公报 -> 中立摘要 -> 入库。
用法: python3 backfill.py <起 YYYY-MM-DD> <止 YYYY-MM-DD>
口径: 与实时流(sources.py)一致 —— 全量, 不做我方关键词过滤、不省略任何 nota。
      相关性完全交给【用户订阅的 地区+关键词】在匹配阶段决定。
      成本由 DeepSeek 摘要承担(实测极低); 信源变多后改用"懒摘要"以恒定成本, 而非预过滤内容。
"""
import sys, os, re, time, datetime, urllib.parse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from engine import Store
from ingest import ingest_items
from backends import summarize
from poller import http_get, strip_html, Seen

def daterange(a, b):
    d = a
    while d <= b:
        yield d
        d += datetime.timedelta(days=1)

def crawl(start, end, store, seen):
    added = scanned = 0
    for d in daterange(start, end):
        idx = f"https://www.dof.gob.mx/index.php?year={d.year}&month={d.month:02d}&day={d.day:02d}"
        try:
            page = http_get(idx)
        except Exception:
            continue
        links = set(re.findall(r"(nota_detalle\.php\?codigo=\d+[^\"'\s>]*)", page))
        for href in links:
            url = urllib.parse.urljoin("https://www.dof.gob.mx/", href)
            if not seen.is_new(url):
                continue
            scanned += 1
            try:
                body = strip_html(http_get(url))[:6000]
                summ = summarize(body, source="DOF 官方公报", url=url, recency=f"{d:%Y-%m-%d}")
                cat = summ.get("category", "")
                tags = ([cat] if cat else []) + (summ.get("tags") or [])
                raw = {"title_zh": summ.get("title_zh", ""), "summary_zh": summ.get("summary_zh", ""), "so_what": "",
                       "region": "墨西哥", "tags": tags, "source_name": "DOF 官方公报", "source_url": url, "recency": f"{d:%Y-%m-%d}"}
                ingest_items(store, [raw]); seen.mark(url); added += 1
                print(f"  +{d:%Y-%m-%d} {raw['title_zh'][:38]}", flush=True)
            except Exception as e:
                print(f"  ! {url[-24:]} {str(e)[:50]}", flush=True)
        time.sleep(0.15)   # 礼貌限速
    return added, scanned

if __name__ == "__main__":
    start = datetime.date.fromisoformat(sys.argv[1]); end = datetime.date.fromisoformat(sys.argv[2])
    base = os.path.dirname(os.path.abspath(__file__))
    store = Store(os.path.join(base, "radar.db")); seen = Seen(os.path.join(base, "seen.db"))
    print(f"== DOF 历史回溯 {start} ~ {end} ==", flush=True)
    added, scanned = crawl(start, end, store, seen)
    print(f"== 完成: 扫描 nota {scanned}, 新入库 {added} 条 ==", flush=True)
