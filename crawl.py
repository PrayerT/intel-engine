#!/usr/bin/env python3
"""按关键词定向爬取(需求驱动, 取代全局常驻 poller)。
媒体: Google News RSS 西语检索(hl=es-419&gl=MX; 需 CONSENT cookie 否则 302 空响应)。
官方: DOF 日期索引近 N 天逐日抓 + 本地西语词过滤(权威一手 + 时间轴友好)。
只取公开元数据(标题/链接/日期/来源); 正文留到处理阶段按需抓。"""
import urllib.parse, urllib.request, re, datetime, sys, os, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from poller import http_get, strip_html, UA

GNEWS = "https://news.google.com/rss/search?q={q}&hl=es-419&gl=MX&ceid=MX:es"
_COOKIE = "CONSENT=YES+cb"

def _get_cookie(url, timeout=25):
    req = urllib.request.Request(url, headers={"User-Agent": UA["User-Agent"], "Cookie": _COOKIE})
    with urllib.request.urlopen(req, timeout=timeout) as r:   # urllib 默认跟随 302
        return r.read().decode("utf-8", "ignore")

def _clean(s):
    return strip_html(re.sub(r"<!\[CDATA\[|\]\]>", "", s or "")).strip()

def _parse_rss(xml):
    items = []
    for m in re.finditer(r"<item>(.*?)</item>", xml, re.S):
        b = m.group(1)
        link = re.search(r"<link>(.*?)</link>", b)
        if not link:
            continue
        title = re.search(r"<title>(.*?)</title>", b)
        date = re.search(r"<pubDate>(.*?)</pubDate>", b)
        src = re.search(r"<source[^>]*>(.*?)</source>", b)
        items.append({"url": _clean(link.group(1)),
                      "title": _clean(title.group(1)) if title else "",
                      "date": _clean(date.group(1)) if date else "",
                      "source_name": _clean(src.group(1)) if src else "Google News"})
    return items

def gnews_search(query, limit=8):
    try:
        xml = _get_cookie(GNEWS.format(q=urllib.parse.quote(query)))
    except Exception:
        return []
    return _parse_rss(xml)[:limit]

def gnews_real_url(gurl, timeout=20):
    """把 Google News 跳转链接(news.google.com/rss/articles/...)解码成真实文章 URL。
    机制: 取文章页的 data-n-a-sg/ts 签名 -> POST batchexecute -> 解出真实 URL。失败返回 None。"""
    try:
        art_id = gurl.split("/articles/")[1].split("?")[0]
    except Exception:
        return None
    try:
        page = _get_cookie("https://news.google.com/rss/articles/" + art_id, timeout=timeout)
        sg = re.search(r'data-n-a-sg="([^"]+)"', page)
        ts = re.search(r'data-n-a-ts="([^"]+)"', page)
        if not (sg and ts):
            return None
        inner = json.dumps(["garturlreq", [["X", "X", ["X", "X"], None, None, 1, 1, "US:en", None, 1, None, None, None, None, None, 0, 1], "X", "X", 1, [1, 1, 1], 1, 1, None, 0, 0, None, 0], art_id, int(ts.group(1)), sg.group(1)])
        freq = json.dumps([[["Fbv4je", inner, None, "generic"]]])
        data = urllib.parse.urlencode({"f.req": freq}).encode()
        req = urllib.request.Request("https://news.google.com/_/DotsSplashUi/data/batchexecute", data=data,
                                     headers={"User-Agent": UA["User-Agent"], "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8"})
        resp = urllib.request.urlopen(req, timeout=timeout).read().decode("utf-8", "ignore")
        for u in re.findall(r'https?://[^\\"\s]+', resp):
            if "google" not in u and "gstatic" not in u:
                return u.replace("\\/", "/")
    except Exception:
        return None
    return None

DOF_INDEX = "https://www.dof.gob.mx/index.php?year={y}&month={m:02d}&day={d:02d}"

def dof_recent(queries, days=10, max_hit=18):
    """近 days 天 DOF 公报中, 正文含任一西语检索词的条目(官方一手 + 时间轴源)。"""
    terms = [q.lower() for q in queries if q]
    today = datetime.date.today(); out = []
    for i in range(days):
        d = today - datetime.timedelta(days=i)
        try:
            html = http_get(DOF_INDEX.format(y=d.year, m=d.month, d=d.day))
        except Exception:
            continue
        for h in set(re.findall(r"(nota_detalle\.php\?codigo=\d+[^\"'\s>]*)", html)):
            url = urllib.parse.urljoin("https://www.dof.gob.mx/", h)
            try:
                body = strip_html(http_get(url))[:4000]
            except Exception:
                continue
            low = body.lower()
            if any(t in low for t in terms):
                out.append({"url": url, "title": "", "date": f"{d:%Y-%m-%d}",
                            "source_name": "DOF 官方公报", "_body": body})
                if len(out) >= max_hit:
                    return out
    return out

def crawl_for_keywords(queries, per_query=8, max_total=60, with_dof=True):
    """对一套关键词定向爬取, 汇总去重后的候选条目(只含元数据 + DOF 命中带正文)。"""
    seen = set(); out = []
    for q in queries:
        for it in gnews_search(q, per_query):
            u = it.get("url")
            if not u or u in seen:
                continue
            seen.add(u); it["region"] = "墨西哥"; it["query"] = q
            out.append(it)
            if len(out) >= max_total:
                return out
    if with_dof:
        for it in dof_recent(queries):
            if it["url"] in seen:
                continue
            seen.add(it["url"]); it["region"] = "墨西哥"
            out.append(it)
    return out

if __name__ == "__main__":
    qs = sys.argv[1:] or ["arancel calzado importación China", "NOM calzado México"]
    res = crawl_for_keywords(qs, per_query=5, with_dof=False)
    print(f"候选 {len(res)} 条:")
    for it in res[:12]:
        print(f"  [{it['source_name']}] {it['title'][:60]} | {it['date'][:16]}")
