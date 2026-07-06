#!/usr/bin/env python3
"""网页前端(外贸专版): 落地页 + 公开搜索(标题级预览+订阅钩子) + 邮箱软门禁 Dashboard。
路由: GET /  GET /search?q=  GET /dashboard?email=  GET /login  POST /subscribe  GET /api/latest  GET /app.css
形态: 主页=产品介绍(无公开信息流); 登录(仅邮箱)后进 Dashboard 看专属信息流(按订阅命中, 完整摘要按需生成)。
成本: 公开页只展示标题级预览(不耗摘要); 完整中文摘要仅在 Dashboard 命中条目上按需生成并缓存。
设计: 深色情报终端风, 单一信号蓝强调色, 分隔线>卡片, 克制动效, 无 AI tell。
"""
import os, sys, json, html, hashlib, sqlite3, urllib.parse, re, threading, mimetypes, time, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from engine import embed, cosine, MATCH_THRESHOLD, KNOWN_REGIONS, ensure_summary
from backends import ask_json, analyze_demand, resolve_region, rewrite_with_region
from pipeline import populate_sub
import analysis

BASE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(BASE, "radar.db")
SUBS_DB = os.path.join(BASE, "subs.db")
DIST = os.path.join(BASE, "dist")  # React 构建产物(SPA);存在则托管,否则回退旧 HTML 渲染

def db():
    c = sqlite3.connect(DB, timeout=30); c.row_factory = sqlite3.Row; return c
def sdb():
    c = sqlite3.connect(SUBS_DB, timeout=30); c.row_factory = sqlite3.Row; return c

def _ensure_schema():
    """幂等迁移: web 不实例化 Store, 故启动时自补 items.raw + subs 新列 + entitlements 表。"""
    try:
        c = sqlite3.connect(DB); c.execute("ALTER TABLE items ADD COLUMN raw TEXT"); c.commit(); c.close()
    except Exception:
        pass
    try:
        c = sqlite3.connect(SUBS_DB)
        for col in ("status TEXT", "expanded TEXT", "expand_note TEXT", "last_crawl REAL", "sentences TEXT"):
            try:
                c.execute(f"ALTER TABLE subs ADD COLUMN {col}"); c.commit()
            except Exception:
                pass
        c.execute("CREATE TABLE IF NOT EXISTS entitlements(user_addr TEXT PRIMARY KEY, tier TEXT, ts REAL)")
        c.execute("CREATE TABLE IF NOT EXISTS sub_items(sub_id TEXT, item_id TEXT, ts REAL, PRIMARY KEY(sub_id,item_id))")
        c.execute("CREATE TABLE IF NOT EXISTS sub_analysis(sub_id TEXT, kind TEXT, content TEXT, ts REAL, PRIMARY KEY(sub_id,kind))")
        c.execute("CREATE TABLE IF NOT EXISTS sub_seen(sub_id TEXT PRIMARY KEY, ts REAL)")
        c.commit(); c.close()
    except Exception:
        pass
_ensure_schema()

_enriching = set()   # 防止并发 dashboard 对同一订阅重复补摘要/分析
def _enrich_paid(email, sub_id, item_ids, topic):
    """付费后台增益: 逐条补完整摘要 -> 生成关联分析 + 时间轴并缓存(均幂等, 已有则跳过)。"""
    if sub_id in _enriching:
        return
    _enriching.add(sub_id)
    try:
        conn = db()
        for iid in item_ids:
            try:
                ensure_summary(conn, iid)
            except Exception:
                pass
        conn.close()
        analysis.build(sub_id, topic)
    finally:
        _enriching.discard(sub_id)

def items(limit=None):
    try:
        c = db(); rows = c.execute("SELECT item_id,title,summary,so_what,region,tags,source_name,source_url,recency FROM items ORDER BY rowid DESC").fetchall(); c.close()
    except Exception:
        return []
    return rows[:limit] if limit else rows

def items_with_emb():
    try:
        c = db(); rows = c.execute("SELECT item_id,title,summary,so_what,region,tags,source_name,source_url,recency,emb FROM items").fetchall(); c.close(); return rows
    except Exception:
        return []

def semantic_search(text, topk=16):
    try:
        q = embed(text)
    except Exception:
        return []
    scored = []
    for it in items_with_emb():
        if not it["emb"]:
            continue
        scored.append((cosine(q, json.loads(it["emb"])), it))
    scored.sort(key=lambda x: x[0], reverse=True)
    return scored[:topk]

def ai_assist(q):
    prompt = (f"用户在一个墨西哥/拉美跨境外贸情报平台搜索「{q}」。基于跨境电商/出海卖家语境："
              "1) 用一句话推测其业务意图; 2) 推荐5个相关细分搜索词(中文)。"
              '只输出JSON: {"intent":"一句话", "terms":["词1","词2","词3","词4","词5"]}')
    d = ask_json(prompt) or {}
    return d.get("intent", ""), [t for t in (d.get("terms") or []) if isinstance(t, str)][:6]

def _clean_sentences(sentences):
    out, seen = [], set()
    for s in (sentences or []):
        if isinstance(s, str):
            s = s.strip()
            if s and s not in seen:
                seen.add(s); out.append(s)
    return out

def _parse_sentences(form):
    """从 POST 表单(parse_qs 结果, 值为列表)取句子列表。新: sentences(换行分隔); 回退: keywords。"""
    raw = (form.get("sentences", [""])[0] or "").strip()
    if raw:
        return _clean_sentences(raw.split("\n"))
    return _clean_sentences([(form.get("keywords", [""])[0] or "").strip()])

def find_sub(email):
    try:
        c = sdb(); r = c.execute("SELECT regions,keywords,query_text,emb,status,expanded,expand_note,sentences FROM subs WHERE channel='email' AND user_addr=?", (email,)).fetchone(); c.close(); return r
    except Exception:
        return None

def get_tier(email):
    try:
        c = sdb(); r = c.execute("SELECT tier FROM entitlements WHERE user_addr=?", (email,)).fetchone(); c.close()
        return (r["tier"] if r and r["tier"] else "free")
    except Exception:
        return "free"

def set_tier(email, tier="paid"):
    """开通/变更套餐(运营在联系用户人工核实后, 经 /api/upgrade 手动开通)。幂等。
    注意: 本函数自身不做鉴权, 鉴权在 /api/upgrade 路由层做(见 _admin_authorized); 正式收费前须接真实支付回执再放行。"""
    c = sdb()
    c.execute("INSERT OR REPLACE INTO entitlements(user_addr,tier,ts) VALUES(?,?,?)", (email, tier, time.time()))
    c.commit(); c.close()

def _admin_authorized(provided):
    """校验管理员令牌(运营手动开通用)。ADMIN_TOKEN 未配置时一律拒绝(fail closed), 防止误开成公网可自助开通。"""
    tok = os.environ.get("ADMIN_TOKEN", "")
    return bool(tok) and provided == tok

def get_seen(sub_id):
    """该订阅上次被真正打开 Dashboard 的时刻;无记录 → None。"""
    try:
        c = sdb(); r = c.execute("SELECT ts FROM sub_seen WHERE sub_id=?", (sub_id,)).fetchone(); c.close()
        return r["ts"] if r and r["ts"] is not None else None
    except Exception:
        return None

def set_seen(sub_id, ts):
    """记录'看过'时刻(进 Dashboard 时调用)。幂等覆盖。"""
    try:
        c = sdb(); c.execute("INSERT OR REPLACE INTO sub_seen(sub_id, ts) VALUES(?,?)", (sub_id, ts)); c.commit(); c.close()
    except Exception:
        pass

HEARTBEAT_NEXT = "约 20 分钟后"   # 对齐 ingest_daemon RSS 增量节奏(RSS_INTERVAL=1200s)

def _new_and_age(item_ts, prev, now):
    """item_ts: {item_id: ts(可空)}; prev: 上次查看 ts 或 None。
    返回 ({item_id: {"isNew":bool, "ageDays":int}}, newCount)。首访(prev=None)一律不标 NEW。"""
    out = {}
    cnt = 0
    for iid, ts in item_ts.items():
        is_new = (prev is not None) and (ts is not None) and (ts > prev)
        age = int((now - ts) // 86400) if ts else 0
        out[iid] = {"isNew": is_new, "ageDays": age}
        if is_new:
            cnt += 1
    return out, cnt

def _fmt_ago(ts, now):
    """时间戳 → '刚刚/N 分钟前/N 小时前/N 天前';空 → '监测中'。"""
    if ts is None:
        return "监测中"
    d = max(0, now - ts)
    if d < 60:
        return "刚刚"
    if d < 3600:
        return f"{int(d // 60)} 分钟前"
    if d < 86400:
        return f"{int(d // 3600)} 小时前"
    return f"{int(d // 86400)} 天前"

def save_sub(email, regions, sentences):
    """regions: list[str] 或 str(向后兼容)。sentences: list[str]。"""
    sentences = _clean_sentences(sentences)
    if isinstance(regions, str):
        regions = [regions]
    regions = [r.strip() for r in (regions or []) if isinstance(r, str) and r.strip()]
    query_text = "\n".join(sentences); emb = embed(query_text)
    sid = hashlib.md5(f"email:{email}".encode()).hexdigest()[:12]
    c = sdb()
    c.execute("CREATE TABLE IF NOT EXISTS subs(sub_id TEXT PRIMARY KEY, channel TEXT, user_addr TEXT, regions TEXT, keywords TEXT, query_text TEXT, emb TEXT, status TEXT, expanded TEXT, expand_note TEXT, last_crawl REAL, sentences TEXT, UNIQUE(channel,user_addr))")
    c.execute("INSERT OR REPLACE INTO subs(sub_id,channel,user_addr,regions,keywords,query_text,emb,status,expanded,expand_note,last_crawl,sentences) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
              (sid, "email", email, json.dumps(regions, ensure_ascii=False), json.dumps(query_text.split(), ensure_ascii=False), query_text, json.dumps(emb), "pending", "", "", None, json.dumps(sentences, ensure_ascii=False)))
    c.commit(); c.close()

def match(sub_emb, regions, topk=24):
    out = []
    for it in items_with_emb():
        if not it["emb"]:
            continue
        if regions and not any(rg in (it["region"] or "") or (it["region"] or "") in rg for rg in regions):
            continue
        sc = cosine(sub_emb, json.loads(it["emb"]))
        if sc >= MATCH_THRESHOLD:
            out.append((sc, it))
    out.sort(key=lambda x: x[0], reverse=True)
    return out[:topk]

# ---------------- 样式 (独立 /app.css) ----------------
APP_CSS = """
:root{
  --bg:#0a0e16; --surface:#0f1420; --surface-2:#141b29; --line:#1d2737;
  --text:#e8edf5; --muted:#8593a8; --faint:#5b6b82; --accent:#5e9bff; --accent-soft:#1a2a47;
  --amber:#e0a33a; --green:#48c79a; --radius:14px; --maxw:1120px;
}
*{box-sizing:border-box;margin:0;padding:0}
html{-webkit-text-size-adjust:100%}
body{font-family:"PingFang SC","HarmonyOS Sans SC","Microsoft YaHei",-apple-system,"Segoe UI",system-ui,sans-serif;
  background:var(--bg);color:var(--text);line-height:1.6;font-size:15px;
  background-image:radial-gradient(1200px 600px at 80% -10%,rgba(94,155,255,.07),transparent 60%);}
a{color:inherit;text-decoration:none}
.wrap{max-width:var(--maxw);margin:0 auto;padding:0 20px}

/* header */
header{position:sticky;top:0;z-index:30;backdrop-filter:blur(12px);
  background:rgba(10,14,22,.78);border-bottom:1px solid var(--line)}
.nav{display:flex;align-items:center;gap:18px;height:60px}
.brand{display:flex;align-items:center;gap:9px;font-weight:700;font-size:16px;letter-spacing:.2px}
.brand .dot{width:9px;height:9px;border-radius:50%;background:var(--accent);box-shadow:0 0 0 4px var(--accent-soft);
  animation:pulse 2.6s ease-in-out infinite}
@keyframes pulse{0%,100%{opacity:1}50%{opacity:.45}}
.nav .sp{flex:1}
.nav a.lnk{color:var(--muted);font-size:14px}.nav a.lnk:hover{color:var(--text)}
.nav .cta{background:var(--accent);color:#06101f;font-weight:600;padding:8px 15px;border-radius:10px;font-size:14px;
  transition:transform .15s,filter .15s}
.nav .cta:hover{filter:brightness(1.08)}.nav .cta:active{transform:translateY(1px)}

/* hero */
.hero{padding:60px 0 30px;max-width:760px}
.hero .kicker{color:var(--accent);font-size:13px;font-weight:600;letter-spacing:.4px;margin-bottom:14px;
  display:inline-flex;align-items:center;gap:8px}
.hero h1{font-size:clamp(30px,5vw,46px);font-weight:760;letter-spacing:-1px;line-height:1.08}
.hero h1 b{color:var(--accent);font-weight:760}
.hero p{color:var(--muted);font-size:17px;margin-top:16px;max-width:60ch}

/* searchbar */
.searchbar{display:flex;gap:10px;margin:26px 0 8px;max-width:680px}
.searchbar input{flex:1;background:var(--surface);border:1px solid var(--line);border-radius:12px;
  padding:14px 16px;color:var(--text);font-size:16px;transition:border-color .15s,box-shadow .15s}
.searchbar input::placeholder{color:var(--faint)}
.searchbar input:focus{outline:none;border-color:var(--accent);box-shadow:0 0 0 3px var(--accent-soft)}
.searchbar button{background:var(--accent);color:#06101f;border:0;border-radius:12px;padding:0 22px;
  font-size:15px;font-weight:600;cursor:pointer;transition:filter .15s}
.searchbar button:hover{filter:brightness(1.08)}

/* layout */
.cols{display:grid;grid-template-columns:1fr;gap:26px;padding:14px 0 70px}
@media(min-width:860px){.cols.with-aside{grid-template-columns:1fr 320px}}
.sectitle{display:flex;align-items:baseline;gap:10px;margin:30px 0 6px}
.sectitle h2{font-size:19px;font-weight:680;letter-spacing:-.3px}
.sectitle .count{color:var(--faint);font-size:13px}

/* feed: 分隔线而非到处卡片 */
.feed{display:flex;flex-direction:column}
.entry{padding:20px 0;border-top:1px solid var(--line);animation:rise .5s ease both}
.entry:first-child{border-top:0}
@keyframes rise{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:none}}
.entry .meta{display:flex;align-items:center;gap:8px;flex-wrap:wrap;font-size:12.5px;color:var(--faint);margin-bottom:7px}
.cat{font-size:11.5px;font-weight:600;padding:2px 9px;border-radius:999px;border:1px solid var(--line);
  background:var(--surface-2);color:var(--muted)}
.cat.pol{color:#d98aa0;border-color:#3a2530}.cat.eco{color:var(--amber);border-color:#3a2f1a}
.cat.log,.cat.tar{color:var(--accent);border-color:var(--accent-soft)}.cat.tech{color:var(--green);border-color:#1c3a30}
.entry h3{font-size:17px;font-weight:640;line-height:1.4;letter-spacing:-.2px}
.entry h3 a:hover{color:var(--accent)}
.entry .sum{color:var(--muted);font-size:14.5px;margin-top:7px;max-width:74ch}
.entry .sum.lock{color:var(--faint);font-size:13px}
.entry .src{margin-top:9px;font-size:12.5px;color:var(--faint)}
.entry .src a{color:var(--accent);opacity:.85}.entry .src a:hover{opacity:1}
.tags{margin-top:9px;display:flex;flex-wrap:wrap;gap:6px}
.tag{font-size:11.5px;color:var(--muted);background:var(--surface);border:1px solid var(--line);border-radius:6px;padding:2px 8px}

/* aside (AI panel + 订阅钩子) */
.aside{align-self:start;position:sticky;top:78px}
.panel{background:var(--surface);border:1px solid var(--line);border-radius:var(--radius);padding:18px;margin-bottom:16px}
.panel h4{font-size:13px;color:var(--muted);font-weight:600;letter-spacing:.3px;margin-bottom:10px;
  display:flex;align-items:center;gap:7px}
.panel .intent{font-size:14.5px;color:var(--text);line-height:1.55}
.chips{display:flex;flex-wrap:wrap;gap:7px;margin-top:4px}
.chip{font-size:13px;color:var(--accent);background:var(--accent-soft);border:1px solid #244372;
  border-radius:999px;padding:5px 12px;transition:filter .15s}.chip:hover{filter:brightness(1.15)}

/* subscribe */
.sub{background:linear-gradient(180deg,var(--surface-2),var(--surface));border:1px solid var(--line);
  border-radius:var(--radius);padding:20px;margin-bottom:16px}
.sub h3{font-size:16px;font-weight:660;margin-bottom:4px}
.sub p{color:var(--muted);font-size:13.5px;margin-bottom:14px}
.field{margin-bottom:11px}.field label{display:block;font-size:12.5px;color:var(--muted);margin-bottom:5px}
.field input,.field select{width:100%;background:var(--bg);border:1px solid var(--line);border-radius:10px;
  padding:11px 13px;color:var(--text);font-size:15px}
.field input:focus,.field select:focus{outline:none;border-color:var(--accent)}
.btn{width:100%;background:var(--accent);color:#06101f;border:0;border-radius:10px;padding:13px;
  font-size:15px;font-weight:600;cursor:pointer;transition:filter .15s}.btn:hover{filter:brightness(1.08)}
.note{font-size:12px;color:var(--faint);text-align:center;margin-top:10px}
footer{border-top:1px solid var(--line);color:var(--faint);font-size:12.5px;padding:24px 0;text-align:center}
.empty{padding:18px;border:1px dashed var(--line);border-radius:var(--radius);color:var(--muted);font-size:14px}

/* landing */
.trust{color:var(--faint);font-size:13px;margin:14px 0 6px;max-width:700px}
.block{padding:46px 0 8px}
.blockhead{margin-bottom:22px}
.blockhead h2{font-size:24px;font-weight:720;letter-spacing:-.5px}
.blockhead p{color:var(--muted);font-size:15px;margin-top:8px}
.features{display:grid;grid-template-columns:repeat(2,1fr);gap:14px}
@media(max-width:640px){.features{grid-template-columns:1fr}}
.feature{background:var(--surface);border:1px solid var(--line);border-radius:var(--radius);padding:20px}
.feature h4{font-size:15.5px;font-weight:660;margin-bottom:7px}
.feature p{color:var(--muted);font-size:14px;line-height:1.55}
.steps{display:grid;grid-template-columns:repeat(3,1fr);gap:16px}
@media(max-width:760px){.steps{grid-template-columns:1fr}}
.step{display:flex;gap:13px;align-items:flex-start;padding:6px 0}
.step .sn{color:var(--accent);font-weight:740;font-size:14px;background:var(--accent-soft);border:1px solid #244372;
  border-radius:9px;padding:5px 10px;flex-shrink:0}
.step h4{font-size:15.5px;font-weight:640;margin-bottom:5px}
.step p{color:var(--muted);font-size:14px;line-height:1.5}
.ctaband{margin:48px 0 20px;padding:34px;background:linear-gradient(180deg,var(--surface-2),var(--surface));
  border:1px solid var(--line);border-radius:18px;text-align:center}
.ctaband h2{font-size:21px;font-weight:700;letter-spacing:-.4px;margin-bottom:18px}
.ctaband .searchbar{margin:0 auto;justify-content:center}

/* phase B: 关联脉络 + 时间轴 */
.thread{padding:11px 0;border-top:1px solid var(--line)}
.thread:first-child{border-top:0}
.thread .tt{font-weight:640;font-size:14.5px}
.thread .ti{color:var(--muted);font-size:13.5px;margin-top:4px;line-height:1.5}
.thread .tl2{color:var(--faint);font-size:12px;margin-top:5px}
.mile{display:flex;gap:12px;padding:10px 0;border-top:1px solid var(--line)}
.mile:first-child{border-top:0}
.mile .md{color:var(--accent);font-size:12.5px;font-weight:600;white-space:nowrap;min-width:90px}
.mile b{font-size:14px;font-weight:620}
.mile .ms{color:var(--muted);font-size:13px;margin-top:3px;line-height:1.45}
.traj{margin-top:12px;padding-top:12px;border-top:1px solid var(--line);font-size:13.5px;line-height:1.55}
.gen{color:var(--faint);font-size:13px}
"""

CAT_CLASS = {"关税": "tar", "海关": "tar", "税务": "tar", "物流": "log", "平台规则": "log", "选品": "log", "支付": "log",
             "宏观经济": "eco", "产业": "eco", "政治": "pol", "社会民生": "pol", "科技": "tech", "体育文娱": "tech"}

def page(title, body, refresh=0):
    mr = f"<meta http-equiv=refresh content={refresh}>" if refresh else ""
    return (f"<!doctype html><html lang=zh><head><meta charset=utf-8>"
            f"<meta name=viewport content='width=device-width,initial-scale=1'>{mr}"
            f"<title>{html.escape(title)}</title><link rel=stylesheet href=/app.css></head><body>"
            f"<header><div class='wrap nav'><a class=brand href=/><span class=dot></span>跨境外贸情报雷达</a>"
            f"<span class=sp></span><a class=lnk href=/#features>覆盖范围</a><a class=lnk href=/login>登录</a>"
            f"<a class=cta href=/login>我的 Dashboard</a></div></header>"
            f"<main class=wrap>{body}</main>"
            f"<footer>跨境外贸情报雷达 · 官方一手源 + 权威媒体 · 公开信息原创摘要 · 标注溯源</footer></body></html>")

def cat_of(tags):
    return tags[0] if tags else ""

def entry_html(it, show_summary=True):
    tags = json.loads(it["tags"]) if it["tags"] else []
    cat = cat_of(tags); cc = CAT_CLASS.get(cat, "")
    rest = "".join(f"<span class=tag>{html.escape(t)}</span>" for t in tags[1:5])
    cat_html = f"<span class='cat {cc}'>{html.escape(cat)}</span>" if cat else ""
    summ = (it["summary"] or "") if "summary" in it.keys() else ""
    if not show_summary:
        sum_html = "<p class='sum lock'>◆ 完整中文摘要 · 付费解锁</p>"
    elif summ:
        sum_html = f"<p class=sum>{html.escape(summ[:230])}</p>"
    else:
        sum_html = "<p class='sum lock'>◆ 完整摘要生成中…</p>"
    return (f"<article class=entry><div class=meta>{cat_html}<span>{html.escape(it['region'] or '')}</span>"
            f"<span>·</span><span>{html.escape(it['source_name'] or '')}</span>"
            f"{('<span>·</span><span>'+html.escape(it['recency'])+'</span>') if it['recency'] else ''}</div>"
            f"<h3><a href='{html.escape(it['source_url'] or '#')}' target=_blank rel=noopener>{html.escape(it['title'] or '')}</a></h3>"
            f"{sum_html}"
            f"<div class=tags>{rest}</div>"
            f"<div class=src><a href='{html.escape(it['source_url'] or '#')}' target=_blank rel=noopener>原文来源 →</a></div></article>")

def searchbar(q=""):
    return (f"<form class=searchbar action=/search method=get><input name=q value='{html.escape(q)}' "
            f"placeholder='搜索：鞋类 关税 · 电子产品进口 · TikTok Shop 入驻 · OXXO 支付'><button>搜索</button></form>")

def region_options(sel="墨西哥"):
    return "".join(f"<option {'selected' if r==sel else ''}>{r}</option>" for r in (["墨西哥"] + [r for r in KNOWN_REGIONS if r != "墨西哥"]))

def sub_block(region="墨西哥", keywords="", email="", title="订阅你的情报雷达", btn="订阅并进入 Dashboard"):
    return (f"<section class=sub id=sub><h3>{html.escape(title)}</h3>"
            f"<p>设定地区与关键词，匹配到的外贸新动态自动汇总到你的 Dashboard。</p>"
            f"<form method=post action=/subscribe>"
            f"<div class=field><label>国家 / 地区</label><select name=region>{region_options(region)}</select></div>"
            f"<div class=field><label>关键词（空格分隔）</label><input name=keywords value='{html.escape(keywords)}' placeholder='鞋类 关税 海外仓' required></div>"
            f"<div class=field><label>邮箱</label><input name=email type=email value='{html.escape(email)}' placeholder='you@example.com' required></div>"
            f"<button class=btn type=submit>{html.escape(btn)}</button>"
            f"<div class=note>仅采集公开/官方信息 · 原创摘要 + 溯源</div></form></section>")

def render_landing():
    n = len(items())
    feats = [("关税 · 海关 · 税务", "TIGIE 税则、反倾销、原产地、IMMEX、进出口管制的官方一手变动"),
             ("各品类进口规定", "纺织/电子/汽配/鞋类/食品/美妆… 进口许可与 NOM 认证，按语义识别、不漏品类"),
             ("物流 · 清关 · 支付", "港口与清关时效、OXXO / SPEI 与跨境支付金融动态"),
             ("电商平台规则", "Mercado Libre、Amazon MX、TikTok Shop、Shein 的政策与费率变化")]
    fhtml = "".join(f"<div class=feature><h4>{html.escape(t)}</h4><p>{html.escape(d)}</p></div>" for t, d in feats)
    steps = [("01", "全网监控", "7×24 抓取墨西哥官方公报(DOF / ANAM)与权威财经媒体"),
             ("02", "AI 按你的关键词筛", "你订阅的品类 / 关键词，AI 语义匹配，只留与你相关的"),
             ("03", "命中即入 Dashboard", "匹配到的新动态客观摘要成中文，进你的专属情报流")]
    shtml = "".join(f"<div class=step><span class=sn>{sn}</span><div><h4>{html.escape(t)}</h4><p>{html.escape(d)}</p></div></div>" for sn, t, d in steps)
    trust = f"已监控 {n} 条外贸情报 · 官方公报 + 权威媒体 · 公开信息原创摘要 · 标注溯源" if n else "官方公报 + 权威媒体 · 公开信息原创摘要 · 标注溯源"
    return page("跨境外贸情报雷达", (
        f"<section class=hero><span class=kicker><span class=dot style='display:inline-block;width:8px;height:8px;border-radius:50%;background:var(--accent)'></span>外贸一手情报 · 7×24 监控</span>"
        f"<h1>墨西哥与拉美外贸情报，<b>第一时间</b>看懂</h1>"
        f"<p>关税、海关、各品类进口规定、物流、支付、平台规则——把西语官方公报与权威媒体的公开信息，客观摘要成中文，按你的关键词精准送达。</p></section>"
        f"{searchbar()}"
        f"<p class=trust>{html.escape(trust)}</p>"
        f"<section id=features class=block><div class=blockhead><h2>覆盖整个外贸大盘</h2>"
        f"<p>外贸不止关税——品类、支付、物流、平台规则都在监控范围</p></div><div class=features>{fhtml}</div></section>"
        f"<section class=block><div class=blockhead><h2>如何运作</h2></div><div class=steps>{shtml}</div></section>"
        f"<section class=ctaband><h2>搜索你的品类或关键词，看到相关情报后一键订阅</h2>{searchbar()}</section>"))

def render_search(q):
    if not q:
        return render_landing()
    hits = semantic_search(q, 16)
    intent, terms = ai_assist(q)
    feed = "".join(entry_html(it, show_summary=False) for _, it in hits) or "<div class=empty>暂无匹配，情报库还在积累。换个关键词试试，或先订阅——有新动态会自动进你的 Dashboard。</div>"
    chips = "".join(f"<a class=chip href='/search?q={urllib.parse.quote(t)}'>{html.escape(t)}</a>" for t in terms) or "<span class=note>—</span>"
    subbox = (f"<section class=sub><h3>订阅「{html.escape(q[:20])}」</h3>"
              f"<p>把这个关键词存为你的情报雷达，命中的新动态自动汇总到 Dashboard。</p>"
              f"<form method=post action=/subscribe>"
              f"<input type=hidden name=keywords value='{html.escape(q)}'>"
              f"<div class=field><label>国家 / 地区</label><select name=region>{region_options()}</select></div>"
              f"<div class=field><label>邮箱</label><input name=email type=email placeholder='you@example.com' required></div>"
              f"<button class=btn type=submit>订阅并进入 Dashboard</button>"
              f"<div class=note>完整中文摘要在 Dashboard 解锁</div></form></section>")
    aside = (f"<aside class=aside>{subbox}"
             f"<div class=panel><h4>◆ AI 解读「{html.escape(q[:18])}」</h4>"
             f"<div class=intent>{html.escape(intent or '正在理解你的搜索…')}</div></div>"
             f"<div class=panel><h4>◆ 推荐细分词</h4><div class=chips>{chips}</div></div></aside>")
    return page(f"搜索 · {q}", (
        f"{searchbar(q)}<div class='cols with-aside'><div>"
        f"<div class=sectitle><h2>「{html.escape(q)}」相关情报</h2><span class=count>{len(hits)} 条 · 标题级预览</span></div>"
        f"<div class=feed>{feed}</div></div>{aside}</div>"))

def render_login(msg="登录进入你的 Dashboard"):
    return page("登录", (
        f"<section class=hero style='max-width:520px'><span class=kicker>● 登录</span>"
        f"<h1 style='font-size:32px'>{html.escape(msg)}</h1>"
        f"<p>输入你订阅时使用的邮箱，即可进入专属情报 Dashboard。</p>"
        f"<form class=searchbar action=/dashboard method=get style='margin-top:22px'>"
        f"<input name=email type=email placeholder='you@example.com' required><button>进入</button></form>"
        f"<p class=note style='text-align:left;margin-top:14px'>还没订阅？<a href=/ style='color:var(--accent)'>去搜索关键词并订阅 →</a></p></section>"))

def upgrade_cta():
    return ("<section class=ctaband style='margin:30px 0 10px'><h2>升级解锁完整分析</h2>"
            "<p style='color:var(--muted);margin-bottom:6px'>每条完整中文摘要 · 跨条关联分析 · 政策时间轴</p>"
            "<p class=note>开通请联系运营（验证期手动开通）</p></section>")

def render_correlation(corr, fresh):
    head = "<div class=panel><h4>◆ 现在该做什么 · 当前风险与动作</h4>"
    if not corr or not corr.get("decisions"):
        return head + "<div class=gen>当前决策分析生成中… 页面会自动刷新</div></div>"
    title_by_id = {it["item_id"]: (it["title"] or "") for it in fresh}   # 按稳定 item_id 映射, 避免位置序号错配
    parts = []
    cc = corr.get("conclusion", "")
    if cc:
        parts.append("<div class=intent style='margin-bottom:10px'>" + html.escape(cc) + "</div>")
    order = {"高": 0, "中高": 1, "中": 2, "低": 3}
    for d in sorted(corr.get("decisions") or [], key=lambda x: order.get(x.get("priority", ""), 9)):
        linked = " · ".join(title_by_id[iid][:18] for iid in (d.get("item_ids") or []) if iid in title_by_id)
        block = "<div class=thread><div class=tt>[" + html.escape(d.get("priority", "")) + "] " + html.escape(d.get("theme", "")) + "</div>"
        block += "<div class=ti>" + html.escape(d.get("judgment", "")) + "</div>"
        if d.get("impact"):
            block += "<div class=ti style='color:#7A857F'>影响：" + html.escape(d.get("impact", "")) + "</div>"
        if d.get("action"):
            block += "<div class=ti><b>建议动作：</b>" + html.escape(d.get("action", "")) + "</div>"
        if linked:
            block += "<div class=tl2>依据：" + html.escape(linked) + "</div>"
        parts.append(block + "</div>")
    return head + "".join(parts) + "</div>"

def _timeline_buckets(t, today):
    """把 timeline 的 nodes 按 生效日 vs today 分到 已生效/即将生效/趋势 三层(请求时计算, 缓存再老也新鲜)。
    生效日缺失时回退模型 status; 规则但无日期 -> 即将生效并标 pending(时点待确认)。"""
    def norm(d):
        d = (d or "").strip()
        if len(d) == 7:                 # YYYY-MM -> YYYY-MM-01 便于比较
            d = d + "-01"
        return d[:10]
    eff, up, tr = [], [], []
    for n in (t.get("nodes") or []):
        if n.get("status") == "trend":
            tr.append({"title": n.get("title", ""), "significance": n.get("significance", "")})
            continue
        ed = norm(n.get("effective_date"))
        node = {"date": ed, "title": n.get("title", ""), "significance": n.get("significance", ""),
                "item_ids": n.get("item_ids") or [], "pending": False}
        if ed:
            (eff if ed <= today else up).append(node)
        elif n.get("status") == "effective":
            eff.append(node)
        else:
            node["pending"] = True
            up.append(node)
    return {"trajectory": t.get("trajectory", ""), "effective": eff, "upcoming": up, "trends": tr}

def render_timeline(tl, fresh):
    head = "<div class=panel><h4>◆ 未来要准备什么 · 政策日历</h4>"
    if not tl or not tl.get("nodes"):
        return head + "<div class=gen>政策日历生成中… 页面会自动刷新</div></div>"
    tb = _timeline_buckets(tl, datetime.date.today().isoformat())
    title_by_id = {it["item_id"]: (it["title"] or "") for it in fresh}
    hstyle = "font-weight:600;font-size:11.5px;color:#7A857F;margin:8px 0 2px"
    def rows(nodes):
        out = ""
        for n in nodes:
            dt = n["date"] or ("时点待确认" if n.get("pending") else "")
            linked = " · ".join(title_by_id[iid][:18] for iid in (n.get("item_ids") or []) if iid in title_by_id)
            out += "<div class=mile><span class=md>" + html.escape(dt) + "</span><div><b>" + html.escape(n["title"]) + "</b>"
            out += "<div class=ms>" + html.escape(n["significance"]) + "</div>"
            if linked:
                out += "<div class=tl2>依据：" + html.escape(linked) + "</div>"
            out += "</div></div>"
        return out
    body = ""
    if tb["effective"]:
        body += "<div style='" + hstyle + "'>① 已生效 · 当前必须遵守</div>" + rows(tb["effective"])
    if tb["upcoming"]:
        body += "<div style='" + hstyle + "'>② 即将生效 · 需提前准备</div>" + rows(tb["upcoming"])
    if tb["trends"]:
        body += "<div style='" + hstyle + "'>③ 趋势研判 · 战略判断</div>"
        for tr in tb["trends"]:
            body += "<div class=mile><div><b>" + html.escape(tr["title"]) + "</b><div class=ms>" + html.escape(tr["significance"]) + "</div></div></div>"
    traj = tb["trajectory"]
    tail = ("<div class=traj>走势研判：" + html.escape(traj) + "</div>") if traj else ""
    return head + body + tail + "</div>"

def _manage_aside(sub, email, regions, title="调整 / 重抓关键词", btn="更新并重抓"):
    cur_kw = " ".join(json.loads(sub["keywords"])) if sub["keywords"] else ""
    cur_region = regions[0] if regions else "墨西哥"
    return ("<div class='cols with-aside'><div></div><aside class=aside>"
            + sub_block(region=cur_region, keywords=cur_kw, email=email, title=title, btn=btn) + "</aside></div>")

def render_dashboard(email):
    if not email or "@" not in email:
        return render_login()
    sub = find_sub(email)
    if not sub:
        body = (f"<section class=hero style='max-width:640px'><span class=kicker>● Dashboard</span>"
                f"<h1 style='font-size:30px'>{html.escape(email)} 还没有订阅</h1>"
                f"<p>填写一个种子关键词，AI 会脑暴出覆盖全链路的检索词、为你定向抓取墨西哥外贸情报。</p></section>"
                f"<div class='cols with-aside'><div></div><aside class=aside>{sub_block(email=email)}</aside></div>")
        return page("Dashboard", body)
    status = (sub["status"] if "status" in sub.keys() else "") or "ready"
    regions = json.loads(sub["regions"]) if sub["regions"] else ["墨西哥"]
    tier = get_tier(email); paid = (tier == "paid")
    badge = "专业版" if paid else "免费版"
    head = (f"<section class=hero style='padding:34px 0 8px'><span class=kicker>● 你的情报雷达 · {badge}</span>"
            f"<h1 style='font-size:30px'>{html.escape(sub['query_text'])}</h1>"
            f"<p style='font-size:15px'>已登录 {html.escape(email)} · <a href=/login style='color:var(--accent)'>切换账号</a></p></section>")
    if status in ("pending", "populating"):
        body = head + "<div class=empty>◆ 正在为你脑暴关键词并定向抓取墨西哥外贸情报，约 1-2 分钟…… 本页会自动刷新，无需操作。</div>"
        return page("Dashboard · 情报生成中", body, refresh=6)
    if status == "error":
        body = head + "<div class=empty>抓取出错了——可在下方重新提交关键词重试。</div>" + _manage_aside(sub, email, regions, title="重试", btn="重新抓取")
        return page("Dashboard", body)
    sub_id = hashlib.md5(f"email:{email}".encode()).hexdigest()[:12]
    sc = sdb(); item_ids = [r["item_id"] for r in sc.execute("SELECT item_id FROM sub_items WHERE sub_id=? ORDER BY rowid DESC", (sub_id,)).fetchall()]; sc.close()
    if paid and item_ids:
        threading.Thread(target=_enrich_paid, args=(email, sub_id, item_ids, sub["query_text"]), daemon=True).start()   # 付费: 后台补摘要+关联+时间轴(全部条目, 不设上限)
    conn = db(); fresh = []
    for iid in item_ids:
        r = conn.execute("SELECT item_id,title,summary,region,tags,source_name,source_url,recency FROM items WHERE item_id=?", (iid,)).fetchone()
        if r:
            fresh.append(r)
    conn.close()
    note = (sub["expand_note"] if "expand_note" in sub.keys() else "") or ""
    expanded = json.loads(sub["expanded"]) if ("expanded" in sub.keys() and sub["expanded"]) else []
    chips = "".join(f"<span class=chip>{html.escape(q)}</span>" for q in expanded[:16])
    body = head
    if note or chips:
        body += (f"<div class=panel style='margin:8px 0 2px'><h4>◆ AI 已为你覆盖的情报维度</h4>"
                 f"<div class=intent>{html.escape(note)}</div>"
                 f"<div class=chips style='margin-top:10px'>{chips}</div></div>")
    corr = tl = None
    if paid:                                  # Phase B: 关联脉络 + 时间轴(付费独享)
        corr = analysis.get_analysis(sub_id, "correlation")
        tl = analysis.get_analysis(sub_id, "timeline")
        body += render_correlation(corr, fresh)
        body += render_timeline(tl, fresh)
    if fresh:
        cnt = f"{len(fresh)} 条 · 完整摘要" if paid else f"{len(fresh)} 条 · 标题级预览"
        body += f"<div class=sectitle><h2>你的专属情报</h2><span class=count>{cnt}</span></div><div class=feed>" + "".join(entry_html(it, show_summary=paid) for it in fresh) + "</div>"
    else:
        body += "<div class=empty>本轮未抓到匹配条目——换个更具体的种子词在下方重试。</div>"
    if not paid:
        body += upgrade_cta()
    body += _manage_aside(sub, email, regions)
    pending = paid and (any((it["summary"] or "") == "" for it in fresh)   # 摘要/分析后台生成中 -> 自动刷新
                        or (len(fresh) >= 2 and (corr is None or tl is None)))
    return page("我的 Dashboard", body, refresh=8 if pending else 0)

# ===== React Dashboard JSON API(按 email 返回该用户订阅的真实情报) =====
_TIER_NUM = {"官方": 4, "权威": 3, "地方": 2, "自媒体": 1}
_NUM_EN = {4: "official", 3: "authority", 2: "local", 1: "self"}
_EN_ZH = {"official": "官方", "authority": "权威", "local": "地方", "self": "自媒体"}


def _tier_zh_for_source(source_url):
    """无 可信度: 标签时按域名查 monitored_sources(发现源时 LLM 判的 tier); 未知返回 ''。
    不做域名字符串启发式(如 .gov→官方)——那会无视地区把别国政府站误判官方; tier 一律以 LLM 分层为准。"""
    if not source_url:
        return ""
    dom = urllib.parse.urlparse(source_url).netloc.lower()
    if dom.startswith("www."):
        dom = dom[4:]
    c = None
    try:
        c = sdb()
        row = c.execute("SELECT tier FROM monitored_sources WHERE domain=?", (dom,)).fetchone()
    except Exception:
        row = None
    finally:
        if c is not None:
            c.close()
    return _EN_ZH.get(row["tier"], "") if row and row["tier"] else ""


def _tier_zh_from_tags(tags):
    for t in tags:
        if t.startswith("可信度:"):
            return t.split(":", 1)[1].strip()
    return ""


def _cat_from_tags(tags):
    for t in tags:
        if not t.startswith("可信度:") and not t.startswith("象限:"):
            return t
    return ""


def _quadrant_from_tags(tags):
    """从 tags 取艾森豪威尔象限(重要紧急/重要不紧急/不重要紧急/不重要不紧急); 旧条目无此标签返回 ""。"""
    for t in tags:
        if t.startswith("象限:"):
            return t.split(":", 1)[1].strip()
    return ""


def api_requirements(email):
    """轻量: 该 email 订阅的句子列表 + 状态, 供定制页回填(不触发任何抓取/增益)。"""
    if not email or "@" not in email:
        return {"exists": False, "sentences": [], "status": ""}
    sub = find_sub(email)
    if not sub:
        return {"exists": False, "sentences": [], "status": ""}
    sentences = []
    if "sentences" in sub.keys() and sub["sentences"]:
        try:
            sentences = json.loads(sub["sentences"]) or []
        except Exception:
            sentences = []
    if not sentences and sub["query_text"]:
        sentences = [sub["query_text"]]   # 旧行兜底
    status = (sub["status"] if "status" in sub.keys() else "") or ""
    return {"exists": True, "sentences": sentences, "status": status}


def _topic_from_sentences(sentences):
    if not sentences:
        return ""
    return sentences[0] if len(sentences) == 1 else f"{sentences[0]} 等{len(sentences)}条需求"


def api_dashboard(email):
    """该 email 订阅的真实 Dashboard 数据 -> 映射成前端组件形状的 dict。"""
    if not email or "@" not in email:
        return {"exists": False, "error": "invalid_email"}
    sub = find_sub(email)
    if not sub:
        return {"exists": False, "email": email}
    status = (sub["status"] if "status" in sub.keys() else "") or "ready"
    regions = json.loads(sub["regions"]) if sub["regions"] else []
    sentences = json.loads(sub["sentences"]) if ("sentences" in sub.keys() and sub["sentences"]) else ([sub["query_text"]] if sub["query_text"] else [])
    topic = _topic_from_sentences(sentences) or sub["query_text"]
    tier = get_tier(email); paid = (tier == "paid")
    expanded = json.loads(sub["expanded"]) if ("expanded" in sub.keys() and sub["expanded"]) else []
    expand_note = (sub["expand_note"] if "expand_note" in sub.keys() else "") or ""
    sub_id = hashlib.md5(f"email:{email}".encode()).hexdigest()[:12]
    sc = sdb(); _si = sc.execute(
        "SELECT item_id, ts FROM sub_items WHERE sub_id=? ORDER BY rowid DESC", (sub_id,)).fetchall(); sc.close()
    item_ids = [r["item_id"] for r in _si]
    item_ts = {r["item_id"]: r["ts"] for r in _si}
    now = time.time()
    prev_seen = get_seen(sub_id)
    new_age, _ = _new_and_age(item_ts, prev_seen, now)
    if paid and item_ids:                       # 付费: 后台补摘要 + 关联 + 时间轴
        threading.Thread(target=_enrich_paid, args=(email, sub_id, item_ids, sub["query_text"]), daemon=True).start()
    ana = analysis.get_item_analysis(sub_id)
    conn = db(); intel = []
    for i, iid in enumerate(item_ids):
        r = conn.execute("SELECT item_id,title,summary,so_what,region,tags,source_name,source_url,recency FROM items WHERE item_id=?", (iid,)).fetchone()
        if not r:
            continue
        tags = json.loads(r["tags"]) if r["tags"] else []
        cred_zh = _tier_zh_from_tags(tags) or _tier_zh_for_source(r["source_url"])
        tnum = _TIER_NUM.get(cred_zh, 2)
        per = ana.get(iid) or {}
        intel.append({
            "id": r["item_id"], "cat": _cat_from_tags(tags) or "情报", "tier": tnum,
            "quadrant": per.get("quadrant") or _quadrant_from_tags(tags),
            "ageLabel": r["recency"] or "", "ageDays": new_age.get(iid, {}).get("ageDays", 0), "isNew": new_age.get(iid, {}).get("isNew", False),
            "title": r["title"] or "", "fact": per.get("so_what") or "",
            "summary": (r["summary"] or "") if paid else "", "source": r["source_name"] or "", "url": r["source_url"] or "",
        })
    conn.close()
    seen = {}                                    # 信源: 从情报来源去重聚合
    for it in intel:
        dom = urllib.parse.urlparse(it["url"]).netloc.lower() if it["url"] else ""
        if dom.startswith("www."):
            dom = dom[4:]
        key = dom or it["source"]
        if key and key not in seen:
            seen[key] = {"domain": dom or it["source"], "name": it["source"] or dom, "tier": _NUM_EN.get(it["tier"], "self"), "rss": False}
    sources = sorted(seen.values(), key=lambda s: {"official": 4, "authority": 3, "local": 2, "self": 1}.get(s["tier"], 1), reverse=True)
    total = len(intel); off = sum(1 for it in intel if it["tier"] == 4); week_new = sum(1 for it in intel if it["isNew"])
    n_off = sum(1 for s in sources if s["tier"] == "official"); n_auth = sum(1 for s in sources if s["tier"] == "authority")
    metrics = [
        {"value": len(sources), "unit": "个", "label": f"监测信源 · 官方{n_off}·权威{n_auth}"},
        {"value": total, "unit": "条", "label": "累计情报"},
        {"value": week_new, "unit": "条", "label": "最新批次", "accent": True},
        {"value": (round(off * 100 / total) if total else 0), "unit": "%", "label": "官方一手占比"},
    ]
    last_crawl_ts = max([t for t in item_ts.values() if t], default=None)
    heartbeat = {"lastCrawl": _fmt_ago(last_crawl_ts, now), "next": HEARTBEAT_NEXT,
                 "official": n_off, "authoritative": n_auth, "newCount": week_new}
    correlation = timeline = None
    if paid:
        by_id = {it["id"]: it for it in intel}          # 按稳定 item_id 映射, 避免位置序号错配
        def _links(item_ids, n=4):
            return [{"label": (by_id[iid]["title"] or "")[:14], "to": iid}
                    for iid in (item_ids or []) if iid in by_id][:n]
        c = analysis.get_analysis(sub_id, "correlation")
        if c and c.get("decisions"):
            decisions = []
            for d in c["decisions"]:
                decisions.append({"theme": d.get("theme", ""), "judgment": d.get("judgment", ""),
                                  "impact": d.get("impact", ""), "priority": d.get("priority", "中"),
                                  "action": d.get("action", ""), "links": _links(d.get("item_ids"))})
            correlation = {"conclusion": c.get("conclusion", ""), "decisions": decisions}
        t = analysis.get_analysis(sub_id, "timeline")
        if t and t.get("nodes"):
            tb = _timeline_buckets(t, datetime.date.today().isoformat())
            def _layer(nodes):
                return [{"date": x["date"], "title": x["title"], "significance": x["significance"],
                         "pending": x["pending"], "links": _links(x.get("item_ids"), 3)} for x in nodes]
            timeline = {"trajectory": tb["trajectory"], "effective": _layer(tb["effective"]),
                        "upcoming": _layer(tb["upcoming"]), "trends": tb["trends"]}
    set_seen(sub_id, now)
    return {"exists": True, "email": email, "status": status, "tier": tier, "topic": topic,
            "regions": regions, "expandNote": expand_note, "expanded": expanded, "intel": intel,
            "sources": sources, "metrics": metrics, "heartbeat": heartbeat, "correlation": correlation, "timeline": timeline}


# ===== 信源发现异步任务(快返回 job_id,后台探活,前端轮询) =====
_DISC_JOBS = {}
_DISC_LOCK = threading.Lock()
_DISC_SEQ = [0]

def _run_discovery(jid, q):
    from concurrent.futures import ThreadPoolExecutor
    from discover import discover_candidates, probe_source
    try:
        c = discover_candidates(q)
    except Exception:
        with _DISC_LOCK:
            _DISC_JOBS[jid] = {"region": "", "phase": "done", "done": True, "sources": []}
        return
    with _DISC_LOCK:
        _DISC_JOBS[jid] = {"region": c["region"], "phase": "verifying", "done": False,
                           "sources": [{"domain": s["domain"], "name": s["name"], "tier": s["tier"],
                                        "status": "verifying", "rss": False} for s in c["sources"]]}

    def _upd(s):
        p = probe_source(s)
        with _DISC_LOCK:
            job = _DISC_JOBS.get(jid)
            if not job:
                return
            for js in job["sources"]:
                if js["domain"] == s["domain"]:
                    js["status"] = "alive" if p["alive"] else "dead"
                    js["rss"] = bool(p["rss_url"])
    with ThreadPoolExecutor(max_workers=16) as ex:
        list(ex.map(_upd, c["sources"]))
    with _DISC_LOCK:
        if jid in _DISC_JOBS:
            _DISC_JOBS[jid]["done"] = True
            _DISC_JOBS[jid]["phase"] = "done"


class H(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="text/html; charset=utf-8"):
        b = body.encode("utf-8"); self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Access-Control-Allow-Origin", "*")
        if ctype.startswith("text/css"):
            self.send_header("Cache-Control", "public, max-age=3600")
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def _serve_dist(self, path):
        """托管 React SPA:静态文件直出,其余路由回退 index.html(BrowserRouter)。dist 不存在则 False。"""
        if not os.path.isdir(DIST):
            return False
        rel = path.lstrip("/") or "index.html"
        fp = os.path.normpath(os.path.join(DIST, rel))
        if not fp.startswith(DIST) or not os.path.isfile(fp):
            fp = os.path.join(DIST, "index.html")   # SPA 路由 fallback
        if not os.path.isfile(fp):
            return False
        ctype = mimetypes.guess_type(fp)[0] or "application/octet-stream"
        with open(fp, "rb") as f:
            data = f.read()
        self.send_response(200); self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)
        return True
    def do_GET(self):
        u = urllib.parse.urlparse(self.path); qs = urllib.parse.parse_qs(u.query)
        if u.path == "/api/latest":
            self._send(200, json.dumps([{"title": it["title"], "region": it["region"], "summary": it["summary"], "source": it["source_name"], "url": it["source_url"]} for it in items(20)], ensure_ascii=False), "application/json")
        elif u.path == "/api/dashboard":
            email = qs.get("email", [""])[0].strip()
            self._send(200, json.dumps(api_dashboard(email), ensure_ascii=False), "application/json")
        elif u.path == "/api/requirements":
            email = qs.get("email", [""])[0].strip()
            self._send(200, json.dumps(api_requirements(email), ensure_ascii=False), "application/json")
        elif u.path == "/api/analyze":
            q = qs.get("q", [""])[0].strip()
            region = qs.get("region", [""])[0].strip()
            result = analyze_demand(q, region) if q else {"roots": [], "groups": []}
            self._send(200, json.dumps(result, ensure_ascii=False), "application/json")
        elif u.path == "/api/resolve_region":
            q = qs.get("q", [""])[0].strip()
            markets = [m.strip() for m in qs.get("markets", [""])[0].split(",") if m.strip()]
            result = resolve_region(q, markets) if q else {"region": "", "source": "needs_completion", "suggestions": [], "country_codes": []}
            self._send(200, json.dumps(result, ensure_ascii=False), "application/json")
        elif u.path == "/api/rewrite":
            q = qs.get("q", [""])[0].strip()
            region = qs.get("region", [""])[0].strip()
            self._send(200, json.dumps({"sentence": rewrite_with_region(q, region)}, ensure_ascii=False), "application/json")
        elif u.path == "/api/analyze/stream":
            # 流式逐节点分析:LLM 边生成边按行推 SSE。X-Accel-Buffering:no 关 CDN(Tengine)缓冲。
            from backends import analyze_stream_lines
            q = qs.get("q", [""])[0].strip()
            region = qs.get("region", [""])[0].strip()
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("X-Accel-Buffering", "no")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            try:
                if q:
                    for ln in analyze_stream_lines(q, region):
                        self.wfile.write(("event: line\ndata: " + ln.replace("\r", "") + "\n\n").encode("utf-8"))
                        self.wfile.flush()
            except Exception as e:
                try:
                    self.wfile.write(("event: err\ndata: " + str(e)[:120].replace("\n", " ") + "\n\n").encode("utf-8")); self.wfile.flush()
                except Exception:
                    pass
            try:
                self.wfile.write(b"event: done\ndata: {}\n\n"); self.wfile.flush()
            except Exception:
                pass
            return
        elif u.path == "/api/discover":
            q = qs.get("q", [""])[0].strip()
            if not q:
                self._send(200, json.dumps({"job_id": ""}, ensure_ascii=False), "application/json"); return
            with _DISC_LOCK:
                _DISC_SEQ[0] += 1
                jid = str(_DISC_SEQ[0])
                _DISC_JOBS[jid] = {"region": "", "phase": "planning", "done": False, "sources": []}
            threading.Thread(target=_run_discovery, args=(jid, q), daemon=True).start()
            self._send(200, json.dumps({"job_id": jid}, ensure_ascii=False), "application/json")
        elif u.path == "/api/discover_status":
            jid = qs.get("id", [""])[0].strip()
            with _DISC_LOCK:
                job = _DISC_JOBS.get(jid) or {"phase": "unknown", "done": True, "sources": [], "region": ""}
                out = json.dumps(job, ensure_ascii=False)
            self._send(200, out, "application/json")
        elif self._serve_dist(u.path):
            return
        else:
            self._send(404, "404")
    def do_POST(self):
        if self.path == "/subscribe":
            ln = int(self.headers.get("Content-Length", 0)); d = urllib.parse.parse_qs(self.rfile.read(ln).decode("utf-8"))
            email = d.get("email", [""])[0].strip()
            regions = [x.strip() for x in d.get("region", [""])[0].replace("\n", ",").split(",") if x.strip()]
            sentences = _parse_sentences(d)
            if not (email and "@" in email and sentences):
                self._send(400, page("出错", "<section class=hero><h1>邮箱或需求无效</h1><a href=/ style='color:var(--accent)'>返回</a></section>")); return
            try:
                save_sub(email, regions, sentences)
                query_text = "\n".join(sentences)
                threading.Thread(target=populate_sub, args=(email, query_text), daemon=True).start()
            except Exception as e:
                self._send(500, page("出错", f"<section class=hero><h1>保存失败</h1><p>{html.escape(str(e)[:80])}</p></section>")); return
            self._send(200, "<!doctype html><meta charset=utf-8><meta http-equiv=refresh content='0;url=/dashboard?email=" + urllib.parse.quote(email) + "'>")
        elif self.path == "/api/upgrade":   # 运营人工核实后手动开通(需 ADMIN_TOKEN, 公网不可自助开通)
            ln = int(self.headers.get("Content-Length", 0)); d = urllib.parse.parse_qs(self.rfile.read(ln).decode("utf-8"))
            token = d.get("token", [""])[0] or self.headers.get("X-Admin-Token", "")
            if not _admin_authorized(token):
                self._send(403, json.dumps({"ok": False, "error": "forbidden"}), "application/json"); return
            email = d.get("email", [""])[0].strip()
            if not (email and "@" in email):
                self._send(400, json.dumps({"ok": False, "error": "invalid_email"}), "application/json"); return
            try:
                set_tier(email, "paid")
            except Exception as e:
                self._send(500, json.dumps({"ok": False, "error": str(e)[:80]}, ensure_ascii=False), "application/json"); return
            self._send(200, json.dumps({"ok": True, "tier": "paid"}), "application/json")
        else:
            self._send(404, "404")
    def log_message(self, *a):
        pass

if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 80
    print(f"web 启动于 :{port}")
    ThreadingHTTPServer(("0.0.0.0", port), H).serve_forever()
