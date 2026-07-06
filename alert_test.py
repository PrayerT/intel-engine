import sqlite3, json, datetime
import analysis, referee, alert

NOW = datetime.datetime(2026, 7, 6, 9, 0, 0)
ALLPASS = {"relevance": {"vote": "pass"}, "freshness": {"vote": "pass"}, "actionability": {"vote": "pass"}}
ONEKILL = {"relevance": {"vote": "kill"}, "freshness": {"vote": "pass"}, "actionability": {"vote": "pass"}}


def _mk(tmp_path, tier="paid"):
    subs_db = str(tmp_path / "subs.db"); radar_db = str(tmp_path / "radar.db")
    s = sqlite3.connect(subs_db)
    s.execute("CREATE TABLE subs(sub_id TEXT PRIMARY KEY, channel TEXT, user_addr TEXT, products TEXT, query_text TEXT)")
    s.execute("INSERT INTO subs VALUES('s1','email','u@x',?, '墨西哥 LED')", (json.dumps(["LED照明灯具"], ensure_ascii=False),))
    s.execute("CREATE TABLE entitlements(user_addr TEXT PRIMARY KEY, tier TEXT, ts REAL)")
    if tier:
        s.execute("INSERT INTO entitlements VALUES('u@x',?,1.0)", (tier,))
    s.execute(analysis.ITEM_ANALYSIS_SCHEMA)
    s.execute(referee.REFEREE_SCHEMA)
    s.execute("CREATE TABLE sub_analysis(sub_id TEXT, kind TEXT, content TEXT, ts REAL, PRIMARY KEY(sub_id,kind))")
    s.execute("CREATE TABLE monitored_sources(domain TEXT PRIMARY KEY, name TEXT, tier TEXT, region TEXT, rss_url TEXT, alive INTEGER, last_seen REAL)")
    s.commit(); s.close()
    r = sqlite3.connect(radar_db)
    r.execute("CREATE TABLE items(item_id TEXT PRIMARY KEY, title TEXT, summary TEXT, so_what TEXT, source_url TEXT, recency TEXT, tags TEXT)")
    r.commit(); r.close()
    return subs_db, radar_db

def _item(radar_db, iid, title="T"):
    r = sqlite3.connect(radar_db)
    r.execute("INSERT OR REPLACE INTO items(item_id,title,summary,source_url,recency,tags) VALUES(?,?,?,?,?,?)",
              (iid, title, "S", "http://x/" + iid, "2026-07-01", "[]"))
    r.commit(); r.close()

def _eligible(subs_db, radar_db, iid, quadrant="重要紧急", votes=ALLPASS, ts=1.0):
    _item(radar_db, iid)
    s = sqlite3.connect(subs_db)
    s.execute("INSERT OR REPLACE INTO sub_item_analysis VALUES('s1',?,?,?,?)", (iid, "sw", quadrant, ts))
    s.execute("INSERT OR REPLACE INTO referee_verdicts VALUES('s1',?,'pass',?,1.0)", (iid, json.dumps(votes)))
    s.commit(); s.close()

def _correlation(subs_db, decisions):
    s = sqlite3.connect(subs_db)
    s.execute("INSERT OR REPLACE INTO sub_analysis VALUES('s1','correlation',?,1.0)",
              (json.dumps({"decisions": decisions}, ensure_ascii=False),))
    s.commit(); s.close()

def _pending(subs_db, radar_db, now=NOW):
    sc = alert._sc(subs_db); alert._ensure_tables(sc); rc = alert._rc(radar_db)
    try:
        return alert.pending_alerts(sc, rc, now)
    finally:
        sc.close(); rc.close()


# ---------------- all_pass 聚合 ----------------
def test_all_pass():
    assert alert.all_pass(json.dumps(ALLPASS)) is True
    assert alert.all_pass(json.dumps(ONEKILL)) is False       # 三票非全 pass
    assert alert.all_pass("{}") is False and alert.all_pass(None) is False


# ---------------- 触发条件 ----------------
def test_pending_all_pass_urgent(tmp_path):
    subs_db, radar_db = _mk(tmp_path)
    _eligible(subs_db, radar_db, "i1")
    out = _pending(subs_db, radar_db)
    assert len(out) == 1 and out[0][1]["item_id"] == "i1"

def test_pending_excludes_one_kill(tmp_path):
    # verdict='pass'(kills=1) 但非三票全 pass -> 严门禁排除(不触发即时提醒)
    subs_db, radar_db = _mk(tmp_path)
    _eligible(subs_db, radar_db, "i1", votes=ONEKILL)
    assert _pending(subs_db, radar_db) == []

def test_pending_excludes_non_urgent(tmp_path):
    subs_db, radar_db = _mk(tmp_path)
    _eligible(subs_db, radar_db, "i1", quadrant="重要不紧急")
    assert _pending(subs_db, radar_db) == []

def test_pending_skips_free_tier(tmp_path):
    subs_db, radar_db = _mk(tmp_path, tier="free")
    _eligible(subs_db, radar_db, "i1")
    assert _pending(subs_db, radar_db) == []                  # 仅付费 Tier2 参与

def test_priority_veto(tmp_path):
    subs_db, radar_db = _mk(tmp_path)
    _eligible(subs_db, radar_db, "i1")
    _correlation(subs_db, [{"priority": "中", "item_ids": ["i1"]}])   # 有 priority 但非高 -> 否决
    assert _pending(subs_db, radar_db) == []

def test_priority_high_passes(tmp_path):
    subs_db, radar_db = _mk(tmp_path)
    _eligible(subs_db, radar_db, "i1")
    _correlation(subs_db, [{"priority": "高", "item_ids": ["i1"]}])
    assert len(_pending(subs_db, radar_db)) == 1


# ---------------- 每日上限 2 ----------------
def test_daily_cap_two(tmp_path):
    subs_db, radar_db = _mk(tmp_path)
    for i in range(3):
        _eligible(subs_db, radar_db, "i%d" % i, ts=float(i))
    out = _pending(subs_db, radar_db)
    assert len(out) == 2                                      # 一次最多 2 条

def test_cap_counts_existing_log_today(tmp_path):
    subs_db, radar_db = _mk(tmp_path)
    for i in range(3):
        _eligible(subs_db, radar_db, "i%d" % i, ts=float(i))
    s = sqlite3.connect(subs_db)                              # 今日已发 1 条 -> 本轮只剩 1 个名额
    s.execute(alert.ALERT_LOG_SCHEMA)
    s.execute("INSERT INTO alert_log VALUES('s1','old',?)", (NOW.timestamp(),))
    s.commit(); s.close()
    assert len(_pending(subs_db, radar_db)) == 1


# ---------------- run: 成功才落 alert_log + 去重 ----------------
def _deliver(ret=True, sink=None):
    def d(tier, event, addr, subject, text, html=None):
        if sink is not None:
            sink.append((tier, event, addr))
        return ret
    return d

def test_run_marks_and_idempotent(tmp_path):
    subs_db, radar_db = _mk(tmp_path)
    _eligible(subs_db, radar_db, "i1")
    sink = []
    st = alert.run(now=NOW, subs_path=subs_db, radar_path=radar_db, deliver=_deliver(True, sink))
    assert st == {"alerts": 1, "sent": 1} and sink[0][1] == alert.notify.ALERT
    c = sqlite3.connect(subs_db); n = c.execute("SELECT COUNT(*) FROM alert_log").fetchone()[0]; c.close()
    assert n == 1
    st2 = alert.run(now=NOW, subs_path=subs_db, radar_path=radar_db, deliver=_deliver(True))
    assert st2 == {"alerts": 0, "sent": 0}                    # 已提醒 -> 不重复

def test_run_no_mark_on_fail(tmp_path):
    subs_db, radar_db = _mk(tmp_path)
    _eligible(subs_db, radar_db, "i1")
    st = alert.run(now=NOW, subs_path=subs_db, radar_path=radar_db, deliver=_deliver(False))
    assert st == {"alerts": 1, "sent": 0}
    c = sqlite3.connect(subs_db); n = c.execute("SELECT COUNT(*) FROM alert_log").fetchone()[0]; c.close()
    assert n == 0                                             # 推送失败 -> 不落 log, 下轮重发
