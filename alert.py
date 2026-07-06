#!/usr/bin/env python3
"""Tier2 即时提醒(ALERT): "即时推送"卖点的自动化兑现。紧跟红方审稿之后跑(ingest_daemon._tick)。

触发条件(全部满足):
  ① 红方【三票全 pass】(verdict='pass' 且 kills==0, 即三裁判无一 kill) —— 比日报门禁更严;
  ② per-用户象限 = 重要紧急;
  ③ 若该条在关联决策里有 priority 字段, 则须 = 高(无 priority 信息则不因此否决 —— 对齐"若有"语义)。
防轰炸: 同订阅每日 ALERT 上限 2 条; 超出的当日不发, 由次日日报的「今天要处理」自然承接(digest 取同样的 pass∧重要紧急)。
仅付费(Tier2)订阅参与。去重: 已提醒过的 (sub,item) 记 alert_log, 不再发。
防锁: 写连接走 engine._harden(WAL + 30s)。
"""
import os, sys, json, time, datetime, sqlite3
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from engine import _harden
from referee import REFEREE_SCHEMA
import analysis, digest, notify

BASE = os.path.dirname(os.path.abspath(__file__))
SUBS = os.path.join(BASE, "subs.db")
RADAR = os.path.join(BASE, "radar.db")

DAILY_CAP = 2
DISCLAIMER = "AI 生成，重大决策请核对原文"
ALERT_LOG_SCHEMA = ("CREATE TABLE IF NOT EXISTS alert_log("
                    "sub_id TEXT, item_id TEXT, ts REAL, PRIMARY KEY(sub_id,item_id))")


def _sc(subs_path=None):
    c = _harden(sqlite3.connect(subs_path or SUBS, timeout=30)); c.row_factory = sqlite3.Row
    return c

def _rc(radar_path=None):
    c = sqlite3.connect("file:" + (radar_path or RADAR) + "?mode=ro", uri=True); c.row_factory = sqlite3.Row
    return c

def _ensure_tables(sc):
    sc.execute("CREATE TABLE IF NOT EXISTS entitlements(user_addr TEXT PRIMARY KEY, tier TEXT, ts REAL)")
    sc.execute("CREATE TABLE IF NOT EXISTS sub_analysis(sub_id TEXT, kind TEXT, content TEXT, ts REAL, PRIMARY KEY(sub_id,kind))")
    sc.execute(analysis.ITEM_ANALYSIS_SCHEMA)
    sc.execute(REFEREE_SCHEMA)
    sc.execute(ALERT_LOG_SCHEMA)
    sc.commit()


def all_pass(votes_json):
    """红方三票是否全 pass(kills==0)。votes={judge:{vote,reason}}; 空/畸形 -> False。"""
    try:
        votes = json.loads(votes_json) if votes_json else {}
    except Exception:
        return False
    if not votes:
        return False
    return all((v or {}).get("vote") == "pass" for v in votes.values())


def _sent_today(sc, sub_id, now):
    start = datetime.datetime.combine(now.date(), datetime.time.min).timestamp()
    return sc.execute("SELECT COUNT(*) FROM alert_log WHERE sub_id=? AND ts>=?", (sub_id, start)).fetchone()[0]


def pending_alerts(sc, rc, now):
    """返回待发 ALERT: [(sub, item_dict)], 已按每日上限与去重收口(仅付费订阅)。
    item_dict: {item_id,title,cred,so_what,action,url,recency,effective}。"""
    out = []
    for sub in digest._paid_subs(sc):
        sub_id = sub["sub_id"]
        remaining = DAILY_CAP - _sent_today(sc, sub_id, now)
        if remaining <= 0:
            continue
        action_map, prio_map = digest._correlation_maps(sc, sub_id)
        eff_map, _ = digest._timeline_maps(sc, sub_id)
        rows = sc.execute(
            "SELECT sia.item_id, sia.so_what, rv.votes_json FROM sub_item_analysis sia "
            "JOIN referee_verdicts rv ON rv.sub_id=sia.sub_id AND rv.item_id=sia.item_id AND rv.verdict='pass' "
            "LEFT JOIN alert_log al ON al.sub_id=sia.sub_id AND al.item_id=sia.item_id "
            "WHERE sia.sub_id=? AND sia.quadrant='重要紧急' AND al.item_id IS NULL "
            "ORDER BY sia.ts DESC", (sub_id,)).fetchall()
        for r in rows:
            if remaining <= 0:
                break
            if not all_pass(r["votes_json"]):           # ① 三票全 pass(严于日报门禁)
                continue
            prio = prio_map.get(r["item_id"], "")
            if prio and prio != "高":                    # ③ 若有 priority 则须=高
                continue
            it = digest._item_row(rc, r["item_id"])
            if not it:
                continue
            eff = eff_map.get(r["item_id"])
            out.append((sub, {
                "item_id": r["item_id"], "title": it["title"] or "",
                "cred": digest._cred(sc, it["tags"], it["source_url"]),
                "so_what": r["so_what"] or it["so_what"] or "",
                "action": action_map.get(r["item_id"], ""), "url": it["source_url"] or "",
                "recency": it["recency"] or "", "effective": eff.isoformat() if eff else ""}))
            remaining -= 1
    return out


def render_alert(sub, item):
    prod = sub.get("product") or "您的订阅"
    subject = f"跨境情报雷达 · 即时提醒（{prod}）"
    tag = f"[{item['cred']}] " if item["cred"] else ""
    L = ["【即时提醒 · 重要紧急】", f"{tag}{item['title']}"]
    if item["so_what"]:
        L.append(f"so_what: {item['so_what']}")
    if item["action"]:
        L.append(f"建议动作: {item['action']}")
    dates = digest._fmt_dates(item["recency"], item["effective"])
    if dates:
        L.append("日期: " + dates)
    if item["url"]:
        L.append("原文: " + item["url"])
    L.append("—— " + DISCLAIMER)
    text = "\n".join(L)
    H = [f"<h3>{digest._esc(subject)}</h3>",
         f"<p><b>【重要紧急】{digest._esc(tag)}{digest._esc(item['title'])}</b></p>"]
    if item["so_what"]:
        H.append(f"<p>so_what: {digest._esc(item['so_what'])}</p>")
    if item["action"]:
        H.append(f"<p>建议动作: {digest._esc(item['action'])}</p>")
    if dates:
        H.append(f"<p><small>{digest._esc(dates)}</small></p>")
    if item["url"]:
        H.append(f'<p><a href="{digest._esc(item["url"])}">原文链接</a></p>')
    H.append(f"<p><small>—— {digest._esc(DISCLAIMER)}</small></p>")
    return subject, text, "".join(H)


def _mark(sc, sub_id, item_id):
    sc.execute("INSERT OR IGNORE INTO alert_log VALUES(?,?,?)", (sub_id, item_id, time.time()))
    sc.commit()


def run(now=None, subs_path=None, radar_path=None, deliver=None):
    """扫描待发 ALERT 逐条即时推送; 推送成功才落 alert_log(失败下轮重来)。
    deliver: 可注入(测试用); 缺省 notify.deliver。返回统计。"""
    now = now or datetime.datetime.now()
    _deliver = deliver or notify.deliver
    sc = _sc(subs_path); _ensure_tables(sc); rc = _rc(radar_path)
    stats = {"alerts": 0, "sent": 0}
    try:
        for sub, item in pending_alerts(sc, rc, now):
            stats["alerts"] += 1
            subject, text, html = render_alert(sub, item)
            if _deliver("paid", notify.ALERT, sub["user_addr"], subject, text, html):
                _mark(sc, sub["sub_id"], item["item_id"])
                stats["sent"] += 1
    finally:
        sc.close(); rc.close()
    return stats


if __name__ == "__main__":
    print("[alert]", run())
