import sqlite3, json, datetime
import analysis, referee, digest


# ---------------- 夹具 ----------------
def _mk(tmp_path, tier="paid"):
    """建 subs.db(subs/entitlements/sub_items/分析/红方/关联时间轴/信源) + radar.db(items) + seen.db(gate)。返回路径三元组。"""
    subs_db = str(tmp_path / "subs.db"); radar_db = str(tmp_path / "radar.db"); seen_db = str(tmp_path / "seen.db")
    s = sqlite3.connect(subs_db)
    s.execute("CREATE TABLE subs(sub_id TEXT PRIMARY KEY, channel TEXT, user_addr TEXT, products TEXT, query_text TEXT)")
    s.execute("INSERT INTO subs VALUES('s1','email','u@x',?, '墨西哥 LED')", (json.dumps(["LED照明灯具"], ensure_ascii=False),))
    s.execute("CREATE TABLE entitlements(user_addr TEXT PRIMARY KEY, tier TEXT, ts REAL)")
    if tier:
        s.execute("INSERT INTO entitlements VALUES('u@x',?,1.0)", (tier,))
    s.execute("CREATE TABLE sub_items(sub_id TEXT, item_id TEXT, ts REAL, PRIMARY KEY(sub_id,item_id))")
    s.execute(analysis.ITEM_ANALYSIS_SCHEMA)
    s.execute(referee.REFEREE_SCHEMA)
    s.execute("CREATE TABLE sub_analysis(sub_id TEXT, kind TEXT, content TEXT, ts REAL, PRIMARY KEY(sub_id,kind))")
    s.execute("CREATE TABLE monitored_sources(domain TEXT PRIMARY KEY, name TEXT, tier TEXT, region TEXT, rss_url TEXT, alive INTEGER, last_seen REAL)")
    s.commit(); s.close()
    r = sqlite3.connect(radar_db)
    r.execute("CREATE TABLE items(item_id TEXT PRIMARY KEY, title TEXT, summary TEXT, so_what TEXT, source_url TEXT, recency TEXT, tags TEXT)")
    r.commit(); r.close()
    return subs_db, radar_db, seen_db


def _item(radar_db, iid, title="T", tags="[]", url="http://x/1", recency="2026-07-01", so_what="", summary="S"):
    r = sqlite3.connect(radar_db)
    r.execute("INSERT OR REPLACE INTO items(item_id,title,summary,so_what,source_url,recency,tags) VALUES(?,?,?,?,?,?,?)",
              (iid, title, summary, so_what, url, recency, tags))
    r.commit(); r.close()

def _analyze(subs_db, iid, quadrant, so_what="sw", ts=1.0):
    s = sqlite3.connect(subs_db)
    s.execute("INSERT OR REPLACE INTO sub_item_analysis VALUES('s1',?,?,?,?)", (iid, so_what, quadrant, ts))
    s.commit(); s.close()

def _verdict(subs_db, iid, verdict="pass", votes=None):
    s = sqlite3.connect(subs_db)
    vj = json.dumps(votes or {}, ensure_ascii=False)
    s.execute("INSERT OR REPLACE INTO referee_verdicts VALUES('s1',?,?,?,1.0)", (iid, verdict, vj))
    s.commit(); s.close()

def _cache(subs_db, kind, obj):
    s = sqlite3.connect(subs_db)
    s.execute("INSERT OR REPLACE INTO sub_analysis VALUES('s1',?,?,1.0)", (kind, json.dumps(obj, ensure_ascii=False)))
    s.commit(); s.close()

def _sub():
    return {"sub_id": "s1", "user_addr": "u@x", "product": "LED照明灯具"}

def _sections(subs_db, radar_db, seen_db, now):
    sc = digest._sc(subs_db); digest._ensure_tables(sc); rc = digest._rc(radar_db)
    try:
        return digest.daily_sections(sc, rc, _sub(), now, seen_path=seen_db)
    finally:
        sc.close(); rc.close()


NOW = datetime.datetime(2026, 7, 6, 9, 0, 0)   # 周一 09:00


# ---------------- 今天要处理: 象限 + 红方 pass 取数 ----------------
def test_handle_now_only_pass_and_urgent(tmp_path):
    subs_db, radar_db, seen_db = _mk(tmp_path)
    for iid in ("i1", "i2", "i3"):
        _item(radar_db, iid, title="T" + iid, tags='["可信度:官方"]')
    _analyze(subs_db, "i1", "重要紧急", so_what="立即评估到岸成本"); _verdict(subs_db, "i1", "pass")
    _analyze(subs_db, "i2", "重要紧急"); _verdict(subs_db, "i2", "kill")          # 被毙 -> 不进
    _analyze(subs_db, "i3", "重要不紧急"); _verdict(subs_db, "i3", "pass")        # 非重要紧急 -> 不进本区
    sec = _sections(subs_db, radar_db, seen_db, NOW)
    ids = [h["item_id"] for h in sec["handle_now"]]
    assert ids == ["i1"]
    assert sec["handle_now"][0]["cred"] == "官方" and sec["handle_now"][0]["so_what"] == "立即评估到岸成本"


def test_handle_now_capped_at_two(tmp_path):
    subs_db, radar_db, seen_db = _mk(tmp_path)
    for i, iid in enumerate(("a", "b", "c")):
        _item(radar_db, iid); _analyze(subs_db, iid, "重要紧急", ts=float(i)); _verdict(subs_db, iid, "pass")
    sec = _sections(subs_db, radar_db, seen_db, NOW)
    assert len(sec["handle_now"]) == 2                       # 上限 2


def test_handle_now_action_from_correlation(tmp_path):
    subs_db, radar_db, seen_db = _mk(tmp_path)
    _item(radar_db, "i1"); _analyze(subs_db, "i1", "重要紧急"); _verdict(subs_db, "i1", "pass")
    _cache(subs_db, "correlation", {"decisions": [{"action": "若在售则建议先备清关文件", "priority": "高", "item_ids": ["i1"]}]})
    sec = _sections(subs_db, radar_db, seen_db, NOW)
    assert sec["handle_now"][0]["action"] == "若在售则建议先备清关文件"


# ---------------- 政策日历倒计时: 里程碑 + 去重 ----------------
def _eff_iso(days):
    return (NOW.date() + datetime.timedelta(days=days)).isoformat()

def test_calendar_milestone_fires_and_dedup(tmp_path):
    subs_db, radar_db, seen_db = _mk(tmp_path)
    _item(radar_db, "c1", title="强制认证新规")
    _analyze(subs_db, "c1", "重要不紧急"); _verdict(subs_db, "c1", "pass")
    _cache(subs_db, "timeline", {"nodes": [{"effective_date": _eff_iso(20), "significance": "生效前须备认证",
                                            "item_ids": ["c1"]}]})
    sc = digest._sc(subs_db); digest._ensure_tables(sc); rc = digest._rc(radar_db)
    try:
        sec1 = digest.daily_sections(sc, rc, _sub(), NOW, seen_path=seen_db)
        assert len(sec1["calendar"]) == 1
        c = sec1["calendar"][0]
        assert c["days_left"] == 20 and c["milestone"] == 30 and c["mark_milestones"] == [30]
        digest._mark_daily(sc, "s1", sec1)                  # 落 reminders
        sec2 = digest.daily_sections(sc, rc, _sub(), NOW, seen_path=seen_db)
        assert sec2["calendar"] == []                       # 同窗口不重复轰炸
    finally:
        sc.close(); rc.close()

def test_calendar_new_milestone_fires_despite_earlier_reminded(tmp_path):
    # 到 7 天窗口仍触发, 即便 30/14 已提醒过
    subs_db, radar_db, seen_db = _mk(tmp_path)
    _item(radar_db, "c1")
    _analyze(subs_db, "c1", "重要不紧急"); _verdict(subs_db, "c1", "pass")
    _cache(subs_db, "timeline", {"nodes": [{"effective_date": _eff_iso(7), "item_ids": ["c1"]}]})
    s = sqlite3.connect(subs_db)
    s.execute(digest.DIGEST_REMINDERS_SCHEMA)
    for m in (30, 14):
        s.execute("INSERT INTO digest_reminders VALUES('s1','c1',?,1.0)", (m,))
    s.commit(); s.close()
    sec = _sections(subs_db, radar_db, seen_db, NOW)
    assert len(sec["calendar"]) == 1 and sec["calendar"][0]["milestone"] == 7

def test_calendar_skips_past_and_no_effective(tmp_path):
    subs_db, radar_db, seen_db = _mk(tmp_path)
    _item(radar_db, "p1"); _analyze(subs_db, "p1", "重要不紧急"); _verdict(subs_db, "p1", "pass")   # 无 timeline -> 无生效日
    _item(radar_db, "p2"); _analyze(subs_db, "p2", "重要不紧急"); _verdict(subs_db, "p2", "pass")
    _cache(subs_db, "timeline", {"nodes": [{"effective_date": _eff_iso(-5), "item_ids": ["p2"]}]})   # 已过期
    sec = _sections(subs_db, radar_db, seen_db, NOW)
    assert sec["calendar"] == []


def test_intel_cap_five_total(tmp_path):
    subs_db, radar_db, seen_db = _mk(tmp_path)
    for iid in ("u1", "u2"):
        _item(radar_db, iid); _analyze(subs_db, iid, "重要紧急"); _verdict(subs_db, iid, "pass")
    nodes = []
    for i in range(5):
        iid = "c%d" % i
        _item(radar_db, iid); _analyze(subs_db, iid, "重要不紧急"); _verdict(subs_db, iid, "pass")
        nodes.append({"effective_date": _eff_iso(5 + i), "item_ids": [iid]})
    _cache(subs_db, "timeline", {"nodes": nodes})
    sec = _sections(subs_db, radar_db, seen_db, NOW)
    assert len(sec["handle_now"]) == 2 and len(sec["calendar"]) == 3 and sec["n_intel"] == 5


# ---------------- 今日要点 ----------------
def test_today_point_variants(tmp_path):
    subs_db, radar_db, seen_db = _mk(tmp_path)
    sec = _sections(subs_db, radar_db, seen_db, NOW)
    assert sec["point"] == "今天无需立即行动。"                # 空态
    _item(radar_db, "i1", title="关税上调"); _analyze(subs_db, "i1", "重要紧急"); _verdict(subs_db, "i1", "pass")
    sec = _sections(subs_db, radar_db, seen_db, NOW)
    assert "需处理" in sec["point"] and "关税上调" in sec["point"]


# ---------------- 监测心跳 ----------------
def test_heartbeat_counts_and_credibility(tmp_path):
    subs_db, radar_db, seen_db = _mk(tmp_path)
    s = sqlite3.connect(subs_db)
    s.execute("INSERT INTO monitored_sources VALUES('dof.gob.mx','DOF','official','墨西哥','',1,1.0)")
    s.execute("INSERT INTO monitored_sources VALUES('blog.x','B','self','墨西哥','',1,1.0)")
    s.commit(); s.close()
    g = sqlite3.connect(seen_db)
    g.execute("CREATE TABLE gate_verdicts(iid TEXT PRIMARY KEY, url TEXT, verdict TEXT, ts REAL)")
    yts = datetime.datetime.combine(NOW.date() - datetime.timedelta(days=1), datetime.time(12, 0)).timestamp()
    g.execute("INSERT INTO gate_verdicts VALUES('a','http://dof.gob.mx/x','accept',?)", (yts,))
    g.execute("INSERT INTO gate_verdicts VALUES('b','http://blog.x/y','accept',?)", (yts,))
    g.execute("INSERT INTO gate_verdicts VALUES('c','http://z/1','reject',?)", (yts,))
    g.commit(); g.close()
    sc = digest._sc(subs_db)
    try:
        hb = digest.heartbeat(day=NOW.date() - datetime.timedelta(days=1), seen_path=seen_db, subs_conn=sc)
    finally:
        sc.close()
    assert hb["candidates"] == 3 and hb["selected"] == 2 and hb["sources"] == 2
    assert hb["credibility"] == {"官方": 1, "权威": 0, "地方": 0, "自媒体": 1}


# ---------------- run_daily: 推送成功才落库 + 幂等 ----------------
def _fake_deliver(ret=True, sink=None):
    def d(tier, event, addr, subject, text, html=None):
        if sink is not None:
            sink.append((tier, event, addr, subject))
        return ret
    return d

def test_run_daily_marks_after_success_and_idempotent(tmp_path):
    subs_db, radar_db, seen_db = _mk(tmp_path)
    _item(radar_db, "i1"); _analyze(subs_db, "i1", "重要紧急"); _verdict(subs_db, "i1", "pass")
    sink = []
    st = digest.run_daily(now=NOW, subs_path=subs_db, radar_path=radar_db, seen_path=seen_db, deliver=_fake_deliver(True, sink))
    assert st == {"subs": 1, "sent": 1, "intel": 1}
    assert sink and sink[0][1] == digest.notify.DIGEST_DAILY
    c = sqlite3.connect(subs_db); n = c.execute("SELECT COUNT(*) FROM digest_sent").fetchone()[0]; c.close()
    assert n == 1
    st2 = digest.run_daily(now=NOW, subs_path=subs_db, radar_path=radar_db, seen_path=seen_db, deliver=_fake_deliver(True))
    assert st2["intel"] == 0                                 # i1 已发 -> 不重复

def test_run_daily_no_mark_on_deliver_fail(tmp_path):
    subs_db, radar_db, seen_db = _mk(tmp_path)
    _item(radar_db, "i1"); _analyze(subs_db, "i1", "重要紧急"); _verdict(subs_db, "i1", "pass")
    st = digest.run_daily(now=NOW, subs_path=subs_db, radar_path=radar_db, seen_path=seen_db, deliver=_fake_deliver(False))
    assert st["sent"] == 0
    c = sqlite3.connect(subs_db); n = c.execute("SELECT COUNT(*) FROM digest_sent").fetchone()[0]; c.close()
    assert n == 0                                            # 推送失败 -> 不落库, 下轮重发

def test_run_daily_skips_free_subs(tmp_path):
    subs_db, radar_db, seen_db = _mk(tmp_path, tier="free")
    _item(radar_db, "i1"); _analyze(subs_db, "i1", "重要紧急"); _verdict(subs_db, "i1", "pass")
    st = digest.run_daily(now=NOW, subs_path=subs_db, radar_path=radar_db, seen_path=seen_db, deliver=_fake_deliver(True))
    assert st["subs"] == 0                                   # 免费订阅不发日报


# ---------------- 渲染 ----------------
def test_render_daily_contains_sections(tmp_path):
    subs_db, radar_db, seen_db = _mk(tmp_path)
    _item(radar_db, "i1", title="关税新规", url="http://dof/x"); _analyze(subs_db, "i1", "重要紧急", so_what="评估成本")
    _verdict(subs_db, "i1", "pass")
    sec = _sections(subs_db, radar_db, seen_db, NOW)
    subject, text, html = digest.render_daily(_sub(), sec)
    assert "今日要点" in text and "今天要处理" in text and "政策日历倒计时" in text and "监测心跳" in text
    assert digest.DISCLAIMER in text and "关税新规" in text and "http://dof/x" in text
    assert "<h2>" in html and "关税新规" in html


# ---------------- 免费周报 ----------------
def test_weekly_top_and_skeleton(tmp_path):
    subs_db, radar_db, seen_db = _mk(tmp_path, tier="free")
    now = NOW
    s = sqlite3.connect(subs_db)
    for iid in ("w1", "w2"):
        s.execute("INSERT INTO sub_items VALUES('s1',?,?)", (iid, now.timestamp() - 3600))
    s.commit(); s.close()
    _item(radar_db, "w1", title="本周动态一", tags='["可信度:权威"]', url="http://a/1")
    _item(radar_db, "w2", title="本周动态二", url="http://a/2")
    _verdict(subs_db, "w2", "kill")                          # 被毙不进周报 Top
    _cache(subs_db, "timeline", {"nodes": [{"effective_date": _eff_iso(40), "title": "新认证生效", "item_ids": ["w1"]}]})
    sc = digest._sc(subs_db); digest._ensure_tables(sc); rc = digest._rc(radar_db)
    try:
        sec = digest.weekly_sections(sc, rc, _sub(), now)
    finally:
        sc.close(); rc.close()
    assert [t["title"] for t in sec["top"]] == ["本周动态一"]        # 只留非 kill
    assert sec["top"][0]["cred"] == "权威" and "so_what" not in sec["top"][0]
    assert sec["calendar_skeleton"] and sec["calendar_skeleton"][0]["title"] == "新认证生效"
    subject, text, html = digest.render_weekly(_sub(), sec)
    assert digest.UPSELL in text and "本周动态一" in text        # Top 无 so_what 已在 sec 层断言
