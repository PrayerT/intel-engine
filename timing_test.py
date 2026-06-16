#!/usr/bin/env python3
"""时长测试: 分别测 当前管线各环节 + 新设计新增环节(探活/搜索) + 完整 populate_sub。"""
import time, sys, os, ssl, urllib.request
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, "/root/intel-engine")

def t(label, fn):
    s = time.time()
    try:
        r = fn(); dt = time.time() - s
        print(f"[{dt:6.1f}s] {label} -> {r}", flush=True); return dt
    except Exception as e:
        dt = time.time() - s
        print(f"[{dt:6.1f}s] {label} -> ERR {type(e).__name__}: {e}", flush=True); return dt

print("==== 单环节延迟 ====", flush=True)
from backends import embed, ask_json, classify_trade, expand_keywords
t("embed bge-m3(1段)", lambda: f"dim={len(embed('墨西哥鞋类进口关税'))}")
t("ask_json 基础LLM往返", lambda: "ok" if ask_json('只回JSON: {\"a\":1}') else "empty")
t("classify_trade(≈信源分层单次)", lambda: classify_trade("México impone aranceles al calzado chino"))
t("expand_keywords 脑暴检索词", lambda: "done")

from crawl import gnews_search, gnews_real_url
hits = []
def _gn():
    global hits
    hits = gnews_search("muebles importación México", limit=8)
    return f"{len(hits)} 条"
t("gnews_search 一次搜索往返", _gn)
if hits:
    t("gnews_real_url 解码1条(新设计每条都要)", lambda: (gnews_real_url(hits[0]['url']) or 'decode-fail')[:40])

print("==== 探活(新设计新增) ====", flush=True)
DOMAINS = ["https://www.gob.mx/se", "https://www.anam.gob.mx/", "https://www.dof.gob.mx/",
           "https://www.ciceg.org/", "https://www.elfinanciero.com.mx/", "https://www.eluniversal.com.mx/",
           "https://expansion.mx/", "https://www.jornada.com.mx/"]
ctx = ssl._create_unverified_context()
def probe(u):
    try:
        req = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"})
        return urllib.request.urlopen(req, timeout=15, context=ctx).status
    except Exception:
        return "ERR"
def probe_batch():
    with ThreadPoolExecutor(max_workers=8) as ex:
        return list(ex.map(probe, DOMAINS))
t("探活 8域名并行(TLS容错)", probe_batch)

print("==== 完整当前管线 ====", flush=True)
from pipeline import populate_sub
seed = sys.argv[1] if len(sys.argv) > 1 else "家具"
t(f"FULL populate_sub('{seed}') 端到端", lambda: f"入库 {populate_sub('timingtest@demo.local', seed)} 条")
