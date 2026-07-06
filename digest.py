#!/usr/bin/env python3
"""日报/周报生成器: 从 sub_item_analysis(象限/so_what) + referee_verdicts(红方 pass) + sub_analysis(关联/时间轴)
组装成付费日报 / 免费周报, 经 notify 路由推送。生成与推送解耦: sections/render 为纯函数(可无网络测试), run_* 才触发 notify。

付费日报(工作日每日一次)分区:
  今日要点     一句话(无事写"今天无需立即行动")
  今天要处理   红方 pass ∧ 象限=重要紧急, 0-2 条(可信度/标题/so_what/建议动作/链接/发布·生效日 + AI 免责行); 跨日去重(digest_sent)
  政策日历倒计时 红方 pass ∧ 象限=重要不紧急 ∧ 有生效日, 按生效日近→远; 生效前 30/14/7/1 天各出现一次(digest_reminders 防重复轰炸)
  监测心跳     昨日 扫描源数/候选数/入选数/可信度分布(取自 seen.db 闸门负缓存 gate_verdicts + monitored_sources)
  硬上限: 全报情报(今天要处理 + 政策日历) ≤5 条。
免费周报: 本周 Top 3-5(标题+可信度+链接, 无 so_what) + 政策日历骨架(只有"何时生效什么") + 一行付费提示。
防锁: 写连接走 engine._harden(WAL + 30s), 与 ingest_daemon 并发写 subs.db 兼容。
"""
import os, sys, json, time, sqlite3, datetime, urllib.parse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from engine import _harden
import analysis                       # parse_date / ITEM_ANALYSIS_SCHEMA(单一真源)
from referee import REFEREE_SCHEMA    # 红方门禁表(单一真源)
import notify

BASE = os.path.dirname(os.path.abspath(__file__))
SUBS = os.path.join(BASE, "subs.db")
RADAR = os.path.join(BASE, "radar.db")
SEEN = os.path.join(BASE, "seen.db")

MILESTONES = (30, 14, 7, 1)          # 政策生效前的提醒节奏(天)
INTEL_CAP = 5                        # 全报情报硬上限
HANDLE_CAP = 2                       # 今天要处理上限
DISCLAIMER = "AI 生成，重大决策请核对原文"
UPSELL = "升级付费版: 每日决策日报 + 关键政策即时提醒 + 逐条 so_what 行动建议。"
_EN_ZH = {"official": "官方", "authority": "权威", "local": "地方", "self": "自媒体"}

DIGEST_SENT_SCHEMA = ("CREATE TABLE IF NOT EXISTS digest_sent("
                      "sub_id TEXT, item_id TEXT, ts REAL, PRIMARY KEY(sub_id,item_id))")
DIGEST_REMINDERS_SCHEMA = ("CREATE TABLE IF NOT EXISTS digest_reminders("
                           "sub_id TEXT, item_id TEXT, milestone INTEGER, ts REAL, "
                           "PRIMARY KEY(sub_id,item_id,milestone))")


# ---------- 连接 ----------
def _sc(subs_path=None):
    c = _harden(sqlite3.connect(subs_path or SUBS, timeout=30)); c.row_factory = sqlite3.Row
    return c

def _rc(radar_path=None):
    c = sqlite3.connect("file:" + (radar_path or RADAR) + "?mode=ro", uri=True); c.row_factory = sqlite3.Row
    return c

def _ensure_tables(sc):
    """建齐 JOIN 依赖的表(分析/红方/日报去重从未跑过时可能缺表)。"""
    sc.execute("CREATE TABLE IF NOT EXISTS entitlements(user_addr TEXT PRIMARY KEY, tier TEXT, ts REAL)")
    sc.execute("CREATE TABLE IF NOT EXISTS sub_analysis(sub_id TEXT, kind TEXT, content TEXT, ts REAL, PRIMARY KEY(sub_id,kind))")
    sc.execute(analysis.ITEM_ANALYSIS_SCHEMA)
    sc.execute(REFEREE_SCHEMA)
    sc.execute(DIGEST_SENT_SCHEMA)
    sc.execute(DIGEST_REMINDERS_SCHEMA)
    sc.commit()


# ---------- 订阅取数 ----------
def _product(products_json, query_text):
    """产品串: products(JSON 数组)优先, 否则回落 query_text。对齐 referee._product_str。"""
    prods = []
    if products_json:
        try:
            prods = [p for p in (json.loads(products_json) or []) if isinstance(p, str) and p]
        except Exception:
            prods = []
    return " / ".join(prods) if prods else (query_text or "")

def _paid_subs(sc):
    rows = sc.execute(
        "SELECT s.sub_id, s.user_addr, s.products, s.query_text FROM subs s "
        "JOIN entitlements e ON e.user_addr=s.user_addr "
        "WHERE s.channel='email' AND e.tier='paid'").fetchall()
    return [{"sub_id": r["sub_id"], "user_addr": r["user_addr"],
             "product": _product(r["products"], r["query_text"])} for r in rows]

def _free_subs(sc):
    rows = sc.execute(
        "SELECT s.sub_id, s.user_addr, s.products, s.query_text FROM subs s "
        "LEFT JOIN entitlements e ON e.user_addr=s.user_addr "
        "WHERE s.channel='email' AND (e.tier IS NULL OR e.tier!='paid')").fetchall()
    return [{"sub_id": r["sub_id"], "user_addr": r["user_addr"],
             "product": _product(r["products"], r["query_text"])} for r in rows]


# ---------- 缓存分析读取(sub_analysis) + 派生映射 ----------
def _cached(sc, sub_id, kind):
    row = sc.execute("SELECT content FROM sub_analysis WHERE sub_id=? AND kind=?", (sub_id, kind)).fetchone()
    try:
        return json.loads(row[0]) if row and row[0] else None
    except Exception:
        return None

def _timeline_maps(sc, sub_id):
    """时间轴 -> ({item_id: 最早生效日(date)}, {item_id: significance})。缺则空。"""
    tl = _cached(sc, sub_id, "timeline") or {}
    eff, sig = {}, {}
    for node in (tl.get("nodes") or []):
        d = analysis.parse_date(node.get("effective_date") or "")
        for iid in (node.get("item_ids") or []):
            if d and (iid not in eff or d < eff[iid]):
                eff[iid] = d
            sig.setdefault(iid, (node.get("significance") or "").strip())
    return eff, sig

def _correlation_maps(sc, sub_id):
    """关联决策 -> ({item_id: 建议动作 action}, {item_id: 优先级 priority})。缺则空。"""
    co = _cached(sc, sub_id, "correlation") or {}
    action, prio = {}, {}
    for d in (co.get("decisions") or []):
        for iid in (d.get("item_ids") or []):
            action.setdefault(iid, (d.get("action") or "").strip())
            prio.setdefault(iid, (d.get("priority") or "").strip())
    return action, prio


# ---------- 单条渲染字段 ----------
def _cred(sc, tags_json, source_url):
    """可信度标签: 优先 items.tags 的 '可信度:xx'; 否则按域名查 monitored_sources 的 LLM tier。未知 ''。"""
    try:
        for t in (json.loads(tags_json) if tags_json else []):
            if isinstance(t, str) and t.startswith("可信度:"):
                return t.split(":", 1)[1].strip()
    except Exception:
        pass
    dom = _domain(source_url)
    if not dom:
        return ""
    try:
        row = sc.execute("SELECT tier FROM monitored_sources WHERE domain=?", (dom,)).fetchone()
        return _EN_ZH.get(row[0], "") if row and row[0] else ""
    except Exception:
        return ""

def _domain(url):
    if not url:
        return ""
    dom = urllib.parse.urlparse(url).netloc.lower()
    return dom[4:] if dom.startswith("www.") else dom

def _item_row(rc, item_id):
    r = rc.execute("SELECT title, summary, so_what, source_url, recency, tags FROM items WHERE item_id=?",
                   (item_id,)).fetchone()
    return r


# ---------- 里程碑(政策日历倒计时去重) ----------
def due_milestone(days_left, reminded):
    """days_left>=0; reminded=该(sub,item)已提醒过的里程碑集合。
    返回 (active_milestone, [本轮要标记的里程碑]) 或 (None, [])。
    active = 已进入(days_left<=m)且未提醒的【最近】里程碑; 标记所有已进入未提醒里程碑(避免订阅晚了补发 30/14 早窗)。"""
    entered = [m for m in MILESTONES if 0 <= days_left <= m and m not in reminded]
    if not entered:
        return None, []
    return min(entered), sorted(entered)


# ---------- 日报分区组装(纯取数, 不推送) ----------
def daily_sections(sc, rc, sub, now, seen_path=None):
    """组装单订阅日报分区(dict)。now=datetime。不写库; marks 由 run_daily 在推送成功后落。"""
    sub_id = sub["sub_id"]; today = now.date()
    action_map, _ = _correlation_maps(sc, sub_id)
    eff_map, sig_map = _timeline_maps(sc, sub_id)

    # 今天要处理: 红方 pass ∧ 象限=重要紧急 ∧ 未在 digest_sent, 新分析优先, 上限 2
    hn_rows = sc.execute(
        "SELECT sia.item_id, sia.so_what FROM sub_item_analysis sia "
        "JOIN referee_verdicts rv ON rv.sub_id=sia.sub_id AND rv.item_id=sia.item_id AND rv.verdict='pass' "
        "LEFT JOIN digest_sent ds ON ds.sub_id=sia.sub_id AND ds.item_id=sia.item_id "
        "WHERE sia.sub_id=? AND sia.quadrant='重要紧急' AND ds.item_id IS NULL "
        "ORDER BY sia.ts DESC LIMIT ?", (sub_id, HANDLE_CAP)).fetchall()
    handle_now = []
    for r in hn_rows:
        it = _item_row(rc, r["item_id"])
        if not it:
            continue
        eff = eff_map.get(r["item_id"])
        handle_now.append({
            "item_id": r["item_id"], "cred": _cred(sc, it["tags"], it["source_url"]),
            "title": it["title"] or "", "so_what": r["so_what"] or it["so_what"] or "",
            "action": action_map.get(r["item_id"], ""), "url": it["source_url"] or "",
            "recency": it["recency"] or "", "effective": eff.isoformat() if eff else ""})

    # 政策日历倒计时: 红方 pass ∧ 象限=重要不紧急 ∧ 有生效日 ∧ 里程碑到期(去重), 近→远, 占满剩余名额
    reminded = {}
    for iid, m in sc.execute("SELECT item_id, milestone FROM digest_reminders WHERE sub_id=?", (sub_id,)).fetchall():
        reminded.setdefault(iid, set()).add(m)
    cal_rows = sc.execute(
        "SELECT sia.item_id, sia.so_what FROM sub_item_analysis sia "
        "JOIN referee_verdicts rv ON rv.sub_id=sia.sub_id AND rv.item_id=sia.item_id AND rv.verdict='pass' "
        "WHERE sia.sub_id=? AND sia.quadrant='重要不紧急'", (sub_id,)).fetchall()
    due = []
    for r in cal_rows:
        eff = eff_map.get(r["item_id"])
        if not eff:
            continue
        days_left = (eff - today).days
        if days_left < 0:
            continue
        active, marks = due_milestone(days_left, reminded.get(r["item_id"], set()))
        if active is None:
            continue
        it = _item_row(rc, r["item_id"])
        if not it:
            continue
        due.append({"item_id": r["item_id"], "days_left": days_left, "milestone": active,
                    "mark_milestones": marks, "effective": eff.isoformat(), "title": it["title"] or "",
                    "significance": sig_map.get(r["item_id"], "") or r["so_what"] or ""})
    due.sort(key=lambda x: x["effective"])                 # 生效日近→远
    calendar = due[:max(0, INTEL_CAP - len(handle_now))]   # 硬上限: 全报 ≤5 条情报

    point = _today_point(handle_now, calendar)
    hb = heartbeat(day=today - datetime.timedelta(days=1), seen_path=seen_path, subs_conn=sc)
    return {"point": point, "handle_now": handle_now, "calendar": calendar,
            "heartbeat": hb, "n_intel": len(handle_now) + len(calendar)}

def _today_point(handle_now, calendar):
    if handle_now:
        return f"今天有 {len(handle_now)} 条重要紧急事项需处理：" + "；".join(h["title"] for h in handle_now)
    if calendar:
        return f"今天无紧急事项；{len(calendar)} 项政策进入倒计时窗口，请留意生效日。"
    return "今天无需立即行动。"


# ---------- 监测心跳 ----------
def heartbeat(day=None, seen_path=None, subs_conn=None):
    """昨日(day)扫描源数/候选数/入选数/可信度分布。数据源: seen.db 闸门 gate_verdicts + monitored_sources。
    day 缺省=昨天; 全部读操作容错(表缺失/无库时返回 0), 心跳不该阻断日报。"""
    day = day or (datetime.date.today() - datetime.timedelta(days=1))
    start = datetime.datetime.combine(day, datetime.time.min).timestamp()
    end = start + 86400
    candidates = selected = 0
    accept_urls = []
    try:
        gc = sqlite3.connect("file:" + (seen_path or SEEN) + "?mode=ro", uri=True)
        rows = gc.execute("SELECT url, verdict FROM gate_verdicts WHERE ts>=? AND ts<?", (start, end)).fetchall()
        gc.close()
        candidates = len(rows)
        accept_urls = [u for (u, v) in rows if v == "accept"]
        selected = len(accept_urls)
    except Exception:
        pass
    dist = {"官方": 0, "权威": 0, "地方": 0, "自媒体": 0}
    sources = 0
    if subs_conn is not None:
        try:
            sources = subs_conn.execute("SELECT COUNT(*) FROM monitored_sources WHERE alive=1").fetchone()[0]
        except Exception:
            sources = 0
        for u in accept_urls:
            dom = _domain(u)
            try:
                row = subs_conn.execute("SELECT tier FROM monitored_sources WHERE domain=?", (dom,)).fetchone()
            except Exception:
                row = None
            zh = _EN_ZH.get(row[0], "") if row and row[0] else ""
            if zh:
                dist[zh] += 1
    return {"day": day.isoformat(), "sources": sources, "candidates": candidates,
            "selected": selected, "credibility": dist}


# ---------- 渲染: 日报(纯文本 + 简单 HTML) ----------
def _fmt_dates(recency, effective):
    parts = []
    if recency:
        parts.append("发布 " + recency)
    if effective:
        parts.append("生效 " + effective)
    return " | ".join(parts)

def render_daily(sub, sec):
    """-> (subject, text, html)。"""
    prod = sub.get("product") or "您的订阅"
    subject = f"跨境情报雷达 · 今日决策日报（{prod}）"
    L = [f"【今日要点】{sec['point']}", ""]
    if sec["handle_now"]:
        L.append("【今天要处理】")
        for h in sec["handle_now"]:
            tag = f"[{h['cred']}] " if h["cred"] else ""
            L.append(f"· {tag}{h['title']}")
            if h["so_what"]:
                L.append(f"    so_what: {h['so_what']}")
            if h["action"]:
                L.append(f"    建议动作: {h['action']}")
            dates = _fmt_dates(h["recency"], h["effective"])
            if dates:
                L.append(f"    日期: {dates}")
            if h["url"]:
                L.append(f"    原文: {h['url']}")
        L.append(f"—— {DISCLAIMER}")
    else:
        L.append("【今天要处理】今天无需立即处理的紧急事项。")
    L.append("")
    if sec["calendar"]:
        L.append("【政策日历倒计时】")
        for c in sec["calendar"]:
            L.append(f"· 距生效 {c['days_left']} 天（生效 {c['effective']}）{c['title']}")
            if c["significance"]:
                L.append(f"    {c['significance']}")
    else:
        L.append("【政策日历倒计时】暂无临近生效的政策节点。")
    L.append("")
    hb = sec["heartbeat"]; cd = hb["credibility"]
    L.append(f"【监测心跳】{hb['day']} 扫描源 {hb['sources']} / 候选 {hb['candidates']} / 入选 {hb['selected']}；"
             f"可信度 官方{cd['官方']} 权威{cd['权威']} 地方{cd['地方']} 自媒体{cd['自媒体']}")
    text = "\n".join(L)
    return subject, text, _daily_html(subject, sec)

def _esc(s):
    return (s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

def _daily_html(subject, sec):
    H = [f"<h2>{_esc(subject)}</h2>", f"<p><b>今日要点：</b>{_esc(sec['point'])}</p>"]
    H.append("<h3>今天要处理</h3>")
    if sec["handle_now"]:
        H.append("<ul>")
        for h in sec["handle_now"]:
            tag = f"[{_esc(h['cred'])}] " if h["cred"] else ""
            li = [f"<b>{tag}{_esc(h['title'])}</b>"]
            if h["so_what"]:
                li.append(f"<br>so_what: {_esc(h['so_what'])}")
            if h["action"]:
                li.append(f"<br>建议动作: {_esc(h['action'])}")
            dates = _fmt_dates(h["recency"], h["effective"])
            if dates:
                li.append(f"<br><small>{_esc(dates)}</small>")
            if h["url"]:
                li.append(f'<br><a href="{_esc(h["url"])}">原文链接</a>')
            H.append("<li>" + "".join(li) + "</li>")
        H.append("</ul>")
        H.append(f"<p><small>—— {_esc(DISCLAIMER)}</small></p>")
    else:
        H.append("<p>今天无需立即处理的紧急事项。</p>")
    H.append("<h3>政策日历倒计时</h3>")
    if sec["calendar"]:
        H.append("<ul>")
        for c in sec["calendar"]:
            s = f"<b>距生效 {c['days_left']} 天</b>（生效 {_esc(c['effective'])}）{_esc(c['title'])}"
            if c["significance"]:
                s += f"<br><small>{_esc(c['significance'])}</small>"
            H.append("<li>" + s + "</li>")
        H.append("</ul>")
    else:
        H.append("<p>暂无临近生效的政策节点。</p>")
    hb = sec["heartbeat"]; cd = hb["credibility"]
    H.append(f"<h3>监测心跳</h3><p><small>{_esc(hb['day'])} 扫描源 {hb['sources']} / 候选 {hb['candidates']} / "
             f"入选 {hb['selected']}；可信度 官方{cd['官方']} 权威{cd['权威']} 地方{cd['地方']} 自媒体{cd['自媒体']}</small></p>")
    return "".join(H)


# ---------- 免费周报 ----------
def weekly_sections(sc, rc, sub, now):
    """本周 Top(标题级, 无 so_what) + 政策日历骨架(何时生效什么)。窗口=近 7 天匹配。"""
    sub_id = sub["sub_id"]; since = now.timestamp() - 7 * 86400
    rows = sc.execute(
        "SELECT si.item_id FROM sub_items si "
        "LEFT JOIN referee_verdicts rv ON rv.sub_id=si.sub_id AND rv.item_id=si.item_id "
        "WHERE si.sub_id=? AND si.ts>=? AND (rv.verdict IS NULL OR rv.verdict='pass') "
        "ORDER BY si.ts DESC", (sub_id, since)).fetchall()
    top = []
    for r in rows:
        it = _item_row(rc, r["item_id"])
        if not it:
            continue
        top.append({"cred": _cred(sc, it["tags"], it["source_url"]),
                    "title": it["title"] or "", "url": it["source_url"] or ""})
        if len(top) >= 5:
            break
    tl = _cached(sc, sub_id, "timeline") or {}
    today = now.date()
    skel = []
    for node in (tl.get("nodes") or []):           # 骨架取时间轴节点自身(何时生效什么), 不逐条 so_what
        d = analysis.parse_date(node.get("effective_date") or "")
        if not d or (d - today).days < 0:
            continue
        skel.append({"effective": d.isoformat(), "title": (node.get("title") or "").strip()})
    skel.sort(key=lambda x: x["effective"])
    return {"top": top[:5], "calendar_skeleton": skel[:6]}

def render_weekly(sub, sec):
    prod = sub.get("product") or "您的订阅"
    subject = f"跨境情报雷达 · 本周周报（{prod}）"
    L = [f"【本周 Top（{prod}）】"]
    if sec["top"]:
        for t in sec["top"]:
            tag = f"[{t['cred']}] " if t["cred"] else ""
            L.append(f"· {tag}{t['title']}  {t['url']}")
    else:
        L.append("· 本周暂无新增命中情报。")
    L.append("")
    L.append("【政策日历骨架（何时生效什么）】")
    if sec["calendar_skeleton"]:
        for s in sec["calendar_skeleton"]:
            L.append(f"· {s['effective']} 生效：{s['title']}")
    else:
        L.append("· 暂无已知生效日的政策节点。")
    L.append("")
    L.append("—— " + UPSELL)
    text = "\n".join(L)
    H = [f"<h2>{_esc(subject)}</h2>", f"<h3>本周 Top（{_esc(prod)}）</h3>"]
    if sec["top"]:
        H.append("<ul>")
        for t in sec["top"]:
            tag = f"[{_esc(t['cred'])}] " if t["cred"] else ""
            H.append(f'<li>{tag}<a href="{_esc(t["url"])}">{_esc(t["title"])}</a></li>')
        H.append("</ul>")
    else:
        H.append("<p>本周暂无新增命中情报。</p>")
    H.append("<h3>政策日历骨架（何时生效什么）</h3>")
    if sec["calendar_skeleton"]:
        H.append("<ul>")
        for s in sec["calendar_skeleton"]:
            H.append(f"<li>{_esc(s['effective'])} 生效：{_esc(s['title'])}</li>")
        H.append("</ul>")
    else:
        H.append("<p>暂无已知生效日的政策节点。</p>")
    H.append(f"<p><b>{_esc(UPSELL)}</b></p>")
    return subject, text, "".join(H)


# ---------- 落库(推送成功后) ----------
def _mark_daily(sc, sub_id, sec):
    now = time.time()
    for h in sec["handle_now"]:
        sc.execute("INSERT OR IGNORE INTO digest_sent VALUES(?,?,?)", (sub_id, h["item_id"], now))
    for c in sec["calendar"]:
        for m in c["mark_milestones"]:
            sc.execute("INSERT OR IGNORE INTO digest_reminders VALUES(?,?,?,?)", (sub_id, c["item_id"], m, now))
    sc.commit()


# ---------- 编排 ----------
def run_daily(now=None, subs_path=None, radar_path=None, seen_path=None, deliver=None):
    """付费订阅逐个组装日报并经 notify 推送; 推送成功才落 digest_sent/digest_reminders(失败下轮重来)。
    deliver: 可注入 notify.deliver 兼容签名的可调用(测试用); 缺省用 notify.deliver。"""
    now = now or datetime.datetime.now()
    _deliver = deliver or notify.deliver
    sc = _sc(subs_path); _ensure_tables(sc); rc = _rc(radar_path)
    stats = {"subs": 0, "sent": 0, "intel": 0}
    try:
        for sub in _paid_subs(sc):
            try:
                sec = daily_sections(sc, rc, sub, now, seen_path=seen_path)
                subject, text, html = render_daily(sub, sec)
                if _deliver("paid", notify.DIGEST_DAILY, sub["user_addr"], subject, text, html):
                    _mark_daily(sc, sub["sub_id"], sec)
                    stats["sent"] += 1; stats["intel"] += sec["n_intel"]
                stats["subs"] += 1
            except Exception as e:
                print(f"[digest] daily sub {sub['sub_id']} err: {e}")
    finally:
        sc.close(); rc.close()
    return stats

def run_weekly(now=None, subs_path=None, radar_path=None, deliver=None):
    """免费订阅逐个组装周报并推送(周报无跨周去重, 窗口天然收敛)。"""
    now = now or datetime.datetime.now()
    _deliver = deliver or notify.deliver
    sc = _sc(subs_path); _ensure_tables(sc); rc = _rc(radar_path)
    stats = {"subs": 0, "sent": 0}
    try:
        for sub in _free_subs(sc):
            try:
                sec = weekly_sections(sc, rc, sub, now)
                subject, text, html = render_weekly(sub, sec)
                if _deliver("free", notify.DIGEST_WEEKLY, sub["user_addr"], subject, text, html):
                    stats["sent"] += 1
                stats["subs"] += 1
            except Exception as e:
                print(f"[digest] weekly sub {sub['sub_id']} err: {e}")
    finally:
        sc.close(); rc.close()
    return stats


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "daily"
    print("[digest]", run_weekly() if mode == "weekly" else run_daily())
