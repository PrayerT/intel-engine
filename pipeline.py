#!/usr/bin/env python3
"""需求驱动管线(取代全局常驻 poller): 只为真实订阅花算力。
订阅触发 -> 关键词脑暴(expand_keywords) -> 定向爬取(crawl_for_keywords) -> 外贸闸门(classify_trade)
-> 入库 Tier1(存正文+向量化, 不摘要) -> 标记 ready。付费深度(摘要/关联/时间轴)在 dashboard 按 tier 触发。
周期复爬 refresh_all 抓增量。"""
import sys, os, time, sqlite3, json, hashlib
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from engine import Store, embed, cosine
from ingest import ingest_items, make_id
from backends import expand_keywords, classify_trade, classify_sources
from crawl import crawl_for_keywords, gnews_real_url
from poller import http_get, strip_html
from discover import discover_sources, crawl_discovered
import sources_store
from urllib.parse import urlparse

BASE = os.path.dirname(os.path.abspath(__file__))
RADAR = os.path.join(BASE, "radar.db")
SUBS = os.path.join(BASE, "subs.db")

def _record_sub_items(email, raws):
    """记录"这个订阅爬到了哪些条目"(v3: 爬取即相关性, dashboard 直接读此表, 不再阈值二次过滤)。"""
    sub_id = hashlib.md5(f"email:{email}".encode()).hexdigest()[:12]
    c = sqlite3.connect(SUBS, timeout=15)
    c.execute("CREATE TABLE IF NOT EXISTS sub_items(sub_id TEXT, item_id TEXT, ts REAL, PRIMARY KEY(sub_id,item_id))")
    now = time.time()
    for r in raws:
        iid = make_id(r.get("source_url", ""), r.get("title_zh", ""))
        c.execute("INSERT OR IGNORE INTO sub_items VALUES(?,?,?)", (sub_id, iid, now))
    try:                                  # 重爬 -> 清旧的关联/时间轴缓存以便重算
        c.execute("DELETE FROM sub_analysis WHERE sub_id=?", (sub_id,))
    except Exception:
        pass
    c.commit(); c.close()

def _set_status(email, status, expanded=None, note=None):
    c = sqlite3.connect(SUBS, timeout=15)
    try:
        if expanded is not None:
            cur = c.execute("UPDATE subs SET status=?, expanded=?, expand_note=?, last_crawl=? WHERE channel='email' AND user_addr=?",
                            (status, json.dumps(expanded, ensure_ascii=False), note or "", time.time(), email))
        else:
            cur = c.execute("UPDATE subs SET status=? WHERE channel='email' AND user_addr=?", (status, email))
        if cur.rowcount == 0:
            print(f"[_set_status] WARN 无匹配订阅: email={email} status={status}(订阅行缺失,状态未更新)")
        c.commit()
    finally:
        c.close()

# 重要性 × 紧急性 -> 艾森豪威尔象限标签(存入 tags, 复用 "可信度:" 同机制; dashboard 据此画优先级热力图)
_QUADRANT = {("high", "high"): "重要紧急", ("high", "low"): "重要不紧急",
             ("low", "high"): "不重要紧急", ("low", "low"): "不重要不紧急"}

def _quad_tag(cls):
    return "象限:" + _QUADRANT.get((cls.get("importance", "low"), cls.get("urgency", "low")), "不重要不紧急")

# 用户产品相关性闸门: 阈值经生产 LED 数据标定(纯产品锚点下 LED cosine 0.44~0.65 / 鞋类 0.28~0.37)
THETA = 0.45

def _filter_decide(scope, item_emb, prod_embs):
    """是否把该条挂给订阅: 无产品锚点->全留; 横向宏观->留(影响所有进口商); 否则需 max cosine(锚点,item)>=THETA。"""
    if not prod_embs:
        return True
    if scope == "horizontal":
        return True
    if not item_emb:
        return False
    return max((cosine(p, item_emb) for p in prod_embs), default=0.0) >= THETA

def _relevance_filter(raws, prod_embs):
    """按用户产品锚点收口 raws(挂载前)。返回 (保留, 丢弃数)。item 向量在 ingest 已存, 此处从 radar.db 读回。"""
    if not prod_embs:
        return raws, 0
    ids = [make_id(r.get("source_url", ""), r.get("title_zh", "")) for r in raws]
    embs = {}
    conn = sqlite3.connect(RADAR, timeout=30)
    try:
        for iid in set(ids):
            row = conn.execute("SELECT emb FROM items WHERE item_id=?", (iid,)).fetchone()
            if row and row[0]:
                try:
                    embs[iid] = json.loads(row[0])
                except Exception:
                    pass
    finally:
        conn.close()
    kept, dropped = [], 0
    for r, iid in zip(raws, ids):
        if _filter_decide(r.get("scope"), embs.get(iid), prod_embs):
            kept.append(r)
        else:
            dropped += 1
    return kept, dropped

def _process_candidate(it):
    """单条候选 -> 闸门 -> (gnews 命中才解码取真实正文) -> 入库 raw。不合格返回 None。"""
    title = it.get("title", "") or ""
    body = it.get("_body")                 # DOF 带正文
    if body is not None:                   # 官方源: 标题常缺, 用正文判定
        cls = classify_trade(title, body[:300])
        if not cls["is_trade"]:
            return None
        url = it["url"]
    else:                                  # Google News: 先用真实标题判定(便宜), 命中才解码抓正文
        cls = classify_trade(title)
        if not cls["is_trade"]:
            return None
        real = gnews_real_url(it["url"])
        if not real:
            return None                    # 解码失败 -> 拿不到真实正文 -> 丢弃, 绝不存跳转页垃圾
        try:
            body = strip_html(http_get(real))[:6000]
        except Exception:
            return None
        if len(body) < 200:
            return None                    # 正文异常/过短 -> 丢
        url = real
    cat = cls["category"]
    tags = [t for t in [cat, _quad_tag(cls)] if t]
    return {"title_zh": cls["title_zh"] or title, "summary_zh": "", "so_what": "",
            "region": "墨西哥", "tags": tags, "scope": cls.get("scope", "vertical"),
            "source_name": it.get("source_name", ""), "source_url": url,
            "recency": it.get("date", ""), "raw_body": body}

_TIER_ZH = {"official": "官方", "authority": "权威", "local": "地方", "self": "自媒体"}

def _dom_of(url):
    dom = urlparse(url or "").netloc.lower()
    return dom[4:] if dom.startswith("www.") else dom

def _stamp_credibility(raws, region):
    """给无 可信度: 标签的 raw(Google News 路径)按域名补 LLM tier:
    已知域名查 monitored_sources, 未知域名一次性 classify_sources 批量判 + 落库, 再写 可信度: 标签。
    可信度是【信源】属性, 同域名只判一次(持久化复用), 不按地区错配。"""
    need = [r for r in raws if not any(t.startswith("可信度:") for t in (r.get("tags") or []))]
    if not need:
        return raws
    dom_raws = {}
    for r in need:
        dom = _dom_of(r.get("source_url"))
        if dom:
            dom_raws.setdefault(dom, []).append(r)
    if not dom_raws:
        return raws
    known = sources_store.tiers_by_domain(list(dom_raws.keys()))
    unknown = [d for d in dom_raws if d not in known]
    if unknown:
        items = [{"domain": d, "title": (dom_raws[d][0].get("title_zh") or ""), "snippet": ""} for d in unknown]
        try:
            cls = classify_sources(items, region) or {}
        except Exception:
            cls = {}
        new_sources = []
        for d in unknown:
            info = cls.get(d) or {}
            tier = info.get("tier") or "self"
            known[d] = tier
            new_sources.append({"domain": d, "name": info.get("name") or dom_raws[d][0].get("source_name") or d,
                                "tier": tier, "rss_url": "", "alive": True})
        try:
            sources_store.upsert_sources(new_sources, region)
        except Exception:
            pass
    for d, rs in dom_raws.items():
        tier_zh = _TIER_ZH.get(known.get(d, ""), "")
        if tier_zh:
            for r in rs:
                r["tags"] = (r.get("tags") or []) + ["可信度:" + tier_zh]
    return raws

def _process_disc(c):
    """发现源候选 -> 外贸闸门 -> 正文 -> raw(region 动态, 可信度暂存 tags)。不合格返回 None。"""
    title = c.get("title", "") or ""
    body = c.get("body") or ""
    cls = classify_trade(title, body[:300])
    if not cls["is_trade"]:
        return None
    if len(body) < 150:                       # Tavily 没给够正文 -> 抓一次
        try:
            body = strip_html(http_get(c["url"]))[:6000]
        except Exception:
            return None
        if len(body) < 150:
            return None
    cat = cls["category"]
    tier_zh = _TIER_ZH.get(c.get("tier"), "")
    tags = [t for t in [cat, (f"可信度:{tier_zh}" if tier_zh else ""), _quad_tag(cls)] if t]
    return {"title_zh": cls["title_zh"] or title, "summary_zh": "", "so_what": "",
            "region": c.get("region") or "全球", "tags": tags, "scope": cls.get("scope", "vertical"),
            "source_name": c.get("source_name", ""), "source_url": c["url"], "recency": "", "raw_body": body}

def _merge_discoveries(discs):
    """逐句 discover_sources 的结果合并: sources 按 domain 去重, candidates 按 url 去重, region 取并集。"""
    sources, seen_dom = [], set()
    cands, seen_url = [], set()
    regions, products, queries = [], [], []
    for d in discs:
        for s in (d.get("sources") or []):
            dom = s.get("domain")
            if dom and dom not in seen_dom:
                seen_dom.add(dom); sources.append(s)
        for c in (d.get("candidates") or []):
            url = c.get("url")
            if url and url not in seen_url:
                seen_url.add(url); cands.append(c)
        rg = (d.get("region") or "").strip()
        if rg and rg not in regions:
            regions.append(rg)
        for p in (d.get("products") or []):
            if p and p not in products:
                products.append(p)
        for q in (d.get("queries") or []):
            if q and q not in queries:
                queries.append(q)
    return {"region": "/".join(regions), "sources": sources, "candidates": cands,
            "products": products, "queries": queries}

def populate_sub(email, query_text):
    """后台任务: 对需求里【每一句】各做信源发现, 跨句合并去重 -> 对合并候选定向抓取 -> 入库。
    无发现源时: 地区确为墨西哥才回退老管线(gnews gl=MX + DOF, 西语专用); 其他地区宁空勿错配。返回新入库条数。"""
    try:
        _set_status(email, "populating")
        sentences = [s for s in (query_text or "").split("\n") if s.strip()] or [query_text]
        discs = []
        for s in sentences:
            try:
                discs.append(discover_sources(s))
            except Exception:
                pass
        disc = _merge_discoveries(discs)
        sources = disc.get("sources", [])
        cands = disc.get("candidates", [])
        if sources and cands:                  # 主路径: AI 全网发现的信源
            proc, expanded = _process_disc, [s["name"] for s in sources]
            alive_n = sum(1 for s in sources if s.get("alive"))
            note = f"逐句发现 {len(sources)} 个「{disc.get('region') or '全球'}」信源(可复爬 {alive_n})"
        else:                                  # 信源发现为空
            fb_region = disc.get("region") or ""
            if "墨西哥" in fb_region:            # gnews(gl=MX,西语)+DOF 是墨西哥专用老管线, 仅地区确为墨西哥时启用
                queries, note = expand_keywords(query_text)
                if not queries:
                    queries = [query_text]
                cands = crawl_for_keywords(queries)
                proc, expanded = _process_candidate, queries
            else:                              # 其他地区: 老管线只产墨西哥情报且会错标地区, 宁空勿错配
                cands, proc, expanded = [], _process_candidate, []
                note = f"未发现「{fb_region or '目标地区'}」可用信源(已跳过墨西哥回退, 避免地区错配)"
        with ThreadPoolExecutor(max_workers=6) as ex:
            results = list(ex.map(proc, cands))
        raws = [r for r in results if r]
        raws = _stamp_credibility(raws, disc.get("region") or "墨西哥")   # 无可信度标签的(gnews)按域名补 LLM tier
        store = Store(RADAR, subs_path=SUBS)
        added = ingest_items(store, raws)
        prod_embs = []                          # 用户产品锚点 -> 相关性收口; 无产品(纯市场需求)则不过滤
        for p in (disc.get("products") or []):
            try:
                prod_embs.append(embed(p))
            except Exception:
                pass
        kept, dropped = _relevance_filter(raws, prod_embs)
        _record_sub_items(email, kept)
        if not raws:
            note = (note + " · 本批未通过外贸筛选或正文抓取失败,暂无入库情报") if note else "暂未发现可用信源,系统将定期重试"
        elif dropped:
            note = (note or "") + f" · 按产品({'/'.join(disc.get('products') or [])})收口: 留 {len(kept)}/{len(raws)}"
        if raws and not kept:
            note = (note or "") + " · 本批暂无与你产品直接相关的情报,系统将定期重试"
        _set_status(email, "ready", expanded=expanded, note=note)
        # 持久化订阅锚点(供 ingest_daemon 的 match / DOF 轮询复用; 无产品则 prod_emb 存 [])
        try:
            pe = json.dumps(prod_embs, ensure_ascii=False)
            c2 = sqlite3.connect(SUBS, timeout=30)
            c2.execute("UPDATE subs SET products=?, prod_emb=?, queries=? WHERE channel='email' AND user_addr=?",
                       (json.dumps(disc.get("products") or [], ensure_ascii=False), pe,
                        json.dumps(disc.get("queries") or [], ensure_ascii=False), email))
            c2.commit(); c2.close()
        except Exception as e:
            print(f"[populate_sub] 锚点持久化失败: {e}")
        try:
            import sources_store
            sources_store.upsert_sources(sources, disc.get("region") or "")
        except Exception as e:
            print(f"[populate_sub] 信源持久化失败: {e}")
        print(f"[populate_sub] {email}: 候选 {len(cands)} 有效 {len(raws)} 收口留 {len(kept)} 入库 {added} | {note}")
        return added
    except Exception as e:
        _set_status(email, "error")
        print(f"[populate_sub] {email} err: {e}")
        return 0

def refresh_all(max_age_hours=20):
    """周期复爬: 对就绪订阅按 last_crawl 复跑, 抓增量(item_id 稳定 -> 自动去重)。"""
    c = sqlite3.connect(SUBS, timeout=15); c.row_factory = sqlite3.Row
    rows = c.execute("SELECT user_addr, query_text, last_crawl FROM subs WHERE channel='email'").fetchall(); c.close()
    now = time.time(); n = 0
    for r in rows:
        if r["last_crawl"] and now - r["last_crawl"] < max_age_hours * 3600:
            continue
        populate_sub(r["user_addr"], r["query_text"]); n += 1
    print(f"[refresh_all] 复爬 {n}/{len(rows)} 个订阅")

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "refresh":
        refresh_all()
    elif len(sys.argv) > 2:
        print("added:", populate_sub(sys.argv[1], sys.argv[2]))
    else:
        print("用法: pipeline.py <email> <query_text>  |  pipeline.py refresh")
