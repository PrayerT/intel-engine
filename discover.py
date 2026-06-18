#!/usr/bin/env python3
"""AI 全网搜索发现信源(取代写死墨西哥源)。

需求 → LLM 规划目标地区 + 国家码 + 本地语言查询(plan_sources)
     → Tavily 海外原生搜索(并行)→ 候选域名(真实存在)
     → 仅【目标地区国家码】的政府域硬判官方;其余交 LLM 结合地区分层
     → 探活(HTTP 200 + RSS 探测,复用 poller 的 TLS 容错 http_get)
     → 带可信度 + RSS 标记的信源表。不设数量上限;地区完全由用户输入决定。

两阶段(供异步发现):
  discover_candidates() — 快步:规划+搜索+分层 → 候选源(未探活),~10s
  probe_source()        — 慢步:单源探活(可并行/后台)
  discover_sources()    — 完整(快步+全部探活),供后台 populate
"""
import os, sys, json, re, urllib.request
from urllib.parse import urlparse, urljoin
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from backends import plan_sources, classify_sources  # import 时触发 _load_env(), 加载 TAVILY key
from poller import http_get

TAVILY_KEY = os.getenv("TAVILY_API_KEY", "")
TIER_RANK = {"official": 4, "authority": 3, "local": 2, "self": 1}
_RSS_PATHS = ["/rss", "/feed", "/rss.xml"]
# 政府标签:仅当配【目标地区国家码】二级域(.gob.mx 配 mx / .gov.ae 配 ae)才判本地官方
_GOV_LABELS = ("gob", "gov", "gouv", "govt", "go", "gc")


def tavily_search(query, max_results=8, timeout=15, include_domains=None, include_raw=False):
    """调 Tavily Search API。include_domains 限定站点;include_raw 取正文。失败返回 []。"""
    if not TAVILY_KEY:
        return []
    payload = {"query": query, "max_results": max_results, "topic": "general"}
    if include_domains:
        payload["include_domains"] = include_domains
    if include_raw:
        payload["include_raw_content"] = "text"
    body = json.dumps(payload).encode()
    req = urllib.request.Request(
        "https://api.tavily.com/search", data=body,
        headers={"Authorization": f"Bearer {TAVILY_KEY}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r).get("results", [])
    except Exception:
        return []


def _root_domain(url):
    host = urlparse(url).netloc.lower()
    return host[4:] if host.startswith("www.") else host


def _is_local_gov(host, ccs):
    """仅当政府域带【目标地区国家码】才判本地官方(.gob.mx 配 mx / .gov.ae 配 ae)。
    他国政府域(中国 .gov.cn、美国裸 .gov)即使是政府站也返回 False,交 LLM 结合地区分层,
    避免「中东查询里 mofcom.gov.cn / trade.gov 被判本地官方」的地区错配。"""
    labels = host.split(".")
    if len(labels) < 3:
        return False
    return labels[-1] in ccs and labels[-2] in _GOV_LABELS


def probe_rss(domain, timeout=12):
    """探活 + 找 RSS。返回: rss_url(有 feed) / ''(可达无 feed) / False(不可达)。"""
    base = "https://" + domain
    try:
        home = http_get(base, timeout=timeout)
    except Exception:
        return False
    m = re.search(
        r'<link[^>]+type=["\']application/(?:rss\+xml|atom\+xml)["\'][^>]*href=["\']([^"\']+)',
        home, re.I)
    if m:
        return urljoin(base, m.group(1))
    for p in _RSS_PATHS:
        try:
            txt = http_get(base + p, timeout=6)
            if "<rss" in txt[:600].lower() or "<feed" in txt[:600].lower():
                return base + p
        except Exception:
            continue
    return ""


def discover_candidates(sentence, per_query=8):
    """快步:规划 + Tavily 搜索 + 分层 → 候选源(未探活)+ 文章命中(hits)。
    返回 {region, ccs, queries, sources:[{domain,name,tier}], hits:[{url,title,content,domain}]}。"""
    plan = plan_sources(sentence)
    queries = plan["queries"] or [sentence]
    region = plan["region"] or "全球"
    ccs = plan.get("country_codes") or []
    products = plan.get("products") or []

    with ThreadPoolExecutor(max_workers=6) as ex:
        batches = list(ex.map(lambda q: tavily_search(q, per_query), queries))
    cand = {}
    hits = []
    seen_url = set()
    for results in batches:
        for r in results:
            url = r.get("url", "")
            dom = _root_domain(url)
            if not dom:
                continue
            if url not in seen_url:
                seen_url.add(url)
                hits.append({"url": url, "title": r.get("title", ""), "content": r.get("content", ""), "domain": dom})
            if dom not in cand:
                cand[dom] = {"domain": dom, "title": r.get("title", ""), "snippet": r.get("content", "")}
    cands = list(cand.values())
    if not cands:
        return {"region": region, "ccs": ccs, "queries": queries, "products": products, "sources": [], "hits": []}

    # 仅【目标地区国家码】的政府域硬判官方;其余交 LLM 结合地区分层
    rest = [c for c in cands if not _is_local_gov(c["domain"], ccs)]
    cls = classify_sources(rest, region)
    sources = []
    for c in cands:
        dom = c["domain"]
        if _is_local_gov(dom, ccs):
            sources.append({"domain": dom, "name": (c["title"][:20] or dom), "tier": "official"})
        else:
            info = cls.get(dom, {"tier": "self", "name": dom})
            sources.append({"domain": dom, "name": info["name"], "tier": info["tier"]})
    sources.sort(key=lambda s: TIER_RANK.get(s["tier"], 1), reverse=True)
    return {"region": region, "ccs": ccs, "queries": queries, "products": products, "sources": sources, "hits": hits}


def probe_source(s):
    """慢步:探活单个源 → 附 alive / rss_url。可并行,也可后台逐个调用。"""
    rss = probe_rss(s["domain"])
    alive = rss is not False
    return {**s, "alive": alive, "rss_url": (rss or "") if alive else ""}


def discover_sources(sentence, per_query=8):
    """完整发现(快步 + 探活标记)。探活仅决定 alive/rss_url(供后续复爬),
    不再作为文章去留的硬门槛: Tavily 已抓正文的命中全部保留, 避免"源真实存在但本机探活不可达"被误杀。
    返回 {region, queries, sources:[全部, 带 alive/rss_url], candidates:[全部命中]}。"""
    c = discover_candidates(sentence, per_query)
    if not c["sources"]:
        return {"region": c["region"], "queries": c["queries"], "products": c.get("products") or [], "sources": [], "candidates": []}
    with ThreadPoolExecutor(max_workers=16) as ex:
        probed = list(ex.map(probe_source, c["sources"]))
    probed.sort(key=lambda s: (s["alive"], TIER_RANK.get(s["tier"], 1)), reverse=True)
    tier_by_dom = {s["domain"]: s["tier"] for s in probed}
    name_by_dom = {s["domain"]: s["name"] for s in probed}
    region = c["region"]
    candidates = [{"url": h["url"], "title": h["title"], "body": h["content"],
                   "tier": tier_by_dom.get(h["domain"], "self"),
                   "source_name": name_by_dom.get(h["domain"], h["domain"]), "region": region}
                  for h in c["hits"]]
    return {"region": region, "queries": c["queries"], "products": c.get("products") or [], "sources": probed, "candidates": candidates}


def crawl_discovered(sources, query, region, per_source=4, max_total=40):
    """对发现的信源,用关键词在各源域名内搜文章(带正文) → 候选条目(带来源可信度 tier)。"""
    seen = set()
    out = []

    def fetch(s):
        return s, tavily_search(query, per_source, include_domains=[s["domain"]], include_raw=True)

    with ThreadPoolExecutor(max_workers=6) as ex:
        for s, results in ex.map(fetch, sources):
            for r in results:
                u = r.get("url")
                if not u or u in seen:
                    continue
                seen.add(u)
                out.append({"url": u, "title": r.get("title", ""),
                            "body": (r.get("raw_content") or r.get("content") or ""),
                            "source_name": s["name"], "tier": s["tier"], "region": region})
                if len(out) >= max_total:
                    return out
    return out


if __name__ == "__main__":
    import time
    q = " ".join(sys.argv[1:]) or "出口小商品到中东"
    t0 = time.time()
    res = discover_sources(q)
    print(f"输入: {q}")
    print(f"地区: {res['region']} | 耗时 {time.time()-t0:.1f}s")
    print(f"规划查询({len(res['queries'])}): {res['queries']}")
    print(f"发现存活信源 {len(res['sources'])} 个:")
    for s in res["sources"]:
        print(f"  [{s['tier']:9}] {s['domain']:30} {s['name']}  RSS={s['rss_url'] or '无'}")
