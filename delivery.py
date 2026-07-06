#!/usr/bin/env python3
"""投递编排器: 把已匹配进 sub_items、未投递的条目经用户通道推出去。
候选取生产已匹配好的 sub_items(不重跑匹配), 查 deliveries 去重, push 成功才写 deliveries。
本轮通道由调用方注入(ingest_daemon 注册 FileChannel→outbox); 真发只需把通道换成 EmailChannel。"""
import os, sqlite3, time
from engine import OutboundAlert
from referee import REFEREE_SCHEMA     # 红方审稿去噪表: 只投递 verdict='pass' 的条目

BASE = os.path.dirname(os.path.abspath(__file__))
SUBS = os.path.join(BASE, "subs.db")
RADAR = os.path.join(BASE, "radar.db")

def route_pending(channels, topk=8, subs_path=None, radar_path=None):
    """channels: {channel_name: Channel}。返回 [(sub_id, 投递条数)]。
    红方门禁: 只把通过审稿(referee_verdicts.verdict='pass')的条目送日报/提醒; 未判/被毙的不投。"""
    sp = subs_path or SUBS; rp = radar_path or RADAR
    sc = sqlite3.connect(sp, timeout=30); sc.row_factory = sqlite3.Row
    sc.execute("CREATE TABLE IF NOT EXISTS deliveries(sub_id TEXT, item_id TEXT, ts REAL, PRIMARY KEY(sub_id,item_id))")
    sc.execute(REFEREE_SCHEMA)          # 表可能尚未建(红方从未跑过) -> 先建, 否则 JOIN 报错
    sc.commit()
    rc = sqlite3.connect(rp, timeout=30); rc.row_factory = sqlite3.Row
    report = []
    try:
        subs = sc.execute("SELECT sub_id, channel, user_addr FROM subs WHERE channel='email'").fetchall()
        for s in subs:
            pend = sc.execute(
                "SELECT si.item_id FROM sub_items si "
                "JOIN referee_verdicts rv ON rv.sub_id=si.sub_id AND rv.item_id=si.item_id AND rv.verdict='pass' "
                "LEFT JOIN deliveries d ON d.sub_id=si.sub_id AND d.item_id=si.item_id "
                "WHERE si.sub_id=? AND d.item_id IS NULL ORDER BY si.ts DESC LIMIT ?",
                (s["sub_id"], topk)).fetchall()
            if not pend:
                continue
            alerts, ids = [], []
            for p in pend:
                it = rc.execute("SELECT title, summary, so_what, source_url, region FROM items WHERE item_id=?",
                                (p["item_id"],)).fetchone()
                if not it:
                    continue
                alerts.append(OutboundAlert(it["title"] or "", it["summary"] or "", it["so_what"] or "",
                                            it["source_url"] or "", it["region"] or "", 0.0))
                ids.append(p["item_id"])
            if not alerts:
                continue
            ch = channels.get(s["channel"])
            if ch and ch.push(s["user_addr"], alerts):
                now = time.time()
                for iid in ids:
                    sc.execute("INSERT OR IGNORE INTO deliveries VALUES(?,?,?)", (s["sub_id"], iid, now))
                sc.commit()
                report.append((s["sub_id"], len(ids)))
        return report
    finally:
        sc.close(); rc.close()
