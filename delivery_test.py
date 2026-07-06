import delivery, sqlite3
from channels import FileChannel

def _seed(subs_db, radar_db, verdicts={"i1": "pass", "i2": "pass"}):
    """默认 i1/i2 均过红方审稿(pass); 传 verdicts 可模拟被毙(kill)或未判(略去某 item)以验门禁。"""
    sc = sqlite3.connect(subs_db)
    sc.execute("CREATE TABLE subs(sub_id TEXT, channel TEXT, user_addr TEXT)")
    sc.execute("CREATE TABLE sub_items(sub_id TEXT, item_id TEXT, ts REAL, PRIMARY KEY(sub_id,item_id))")
    sc.execute("INSERT INTO subs VALUES('s1','email','u@x')")
    sc.execute("INSERT INTO sub_items VALUES('s1','i1',100.0)")
    sc.execute("INSERT INTO sub_items VALUES('s1','i2',200.0)")
    sc.execute("CREATE TABLE referee_verdicts(sub_id TEXT, item_id TEXT, verdict TEXT, votes_json TEXT, ts REAL, PRIMARY KEY(sub_id,item_id))")
    for iid, vd in verdicts.items():
        sc.execute("INSERT INTO referee_verdicts VALUES('s1',?,?,'{}',1.0)", (iid, vd))
    sc.commit(); sc.close()
    rc = sqlite3.connect(radar_db)
    rc.execute("CREATE TABLE items(item_id TEXT PRIMARY KEY, title TEXT, summary TEXT, so_what TEXT, region TEXT, source_url TEXT)")
    rc.execute("INSERT INTO items(item_id,title,summary,so_what,region,source_url) VALUES('i1','T1','S1','SW1','墨西哥','http://x/1')")
    rc.execute("INSERT INTO items(item_id,title,summary,so_what,region,source_url) VALUES('i2','T2','S2','SW2','墨西哥','http://x/2')")
    rc.commit(); rc.close()

def test_route_pending_delivers_then_idempotent(tmp_path):
    subs_db = str(tmp_path / "subs.db"); radar_db = str(tmp_path / "radar.db"); _seed(subs_db, radar_db)
    ch = {"email": FileChannel(inbox="_none", outbox_dir=str(tmp_path / "outbox"))}
    rep = delivery.route_pending(ch, subs_path=subs_db, radar_path=radar_db)
    assert rep == [("s1", 2)]
    c = sqlite3.connect(subs_db); n = c.execute("SELECT COUNT(*) FROM deliveries").fetchone()[0]; c.close()
    assert n == 2                                  # deliveries 写入
    rep2 = delivery.route_pending(ch, subs_path=subs_db, radar_path=radar_db)
    assert rep2 == []                              # 幂等:已投递不再投

def test_route_pending_push_fail_no_mark(tmp_path):
    subs_db = str(tmp_path / "subs.db"); radar_db = str(tmp_path / "radar.db"); _seed(subs_db, radar_db)
    class DeadChannel:
        def push(self, addr, alerts): return False
    rep = delivery.route_pending({"email": DeadChannel()}, subs_path=subs_db, radar_path=radar_db)
    assert rep == []
    c = sqlite3.connect(subs_db); n = c.execute("SELECT COUNT(*) FROM deliveries").fetchone()[0]; c.close()
    assert n == 0                                  # push 失败 → 不写 deliveries(下轮重试)

def test_route_pending_unknown_channel(tmp_path):
    subs_db = str(tmp_path / "subs.db"); radar_db = str(tmp_path / "radar.db"); _seed(subs_db, radar_db)
    # 订阅 channel='email', 但注入的 channels 里只有 'feishu' → channels.get('email')=None → 跳过
    rep = delivery.route_pending({"feishu": object()}, subs_path=subs_db, radar_path=radar_db)
    assert rep == []
    c = sqlite3.connect(subs_db); n = c.execute("SELECT COUNT(*) FROM deliveries").fetchone()[0]; c.close()
    assert n == 0

def test_route_pending_only_delivers_referee_pass(tmp_path):
    # 红方门禁: i1 pass / i2 kill → 只投 i1(去噪)
    subs_db = str(tmp_path / "subs.db"); radar_db = str(tmp_path / "radar.db")
    _seed(subs_db, radar_db, verdicts={"i1": "pass", "i2": "kill"})
    ch = {"email": FileChannel(inbox="_none", outbox_dir=str(tmp_path / "outbox"))}
    rep = delivery.route_pending(ch, subs_path=subs_db, radar_path=radar_db)
    assert rep == [("s1", 1)]
    c = sqlite3.connect(subs_db); ids = [r[0] for r in c.execute("SELECT item_id FROM deliveries")]; c.close()
    assert ids == ["i1"]                            # 被毙的 i2 不投

def test_route_pending_skips_unjudged(tmp_path):
    # 尚未审稿(无 verdict 行)的匹配条目不投 —— 等红方判过再说
    subs_db = str(tmp_path / "subs.db"); radar_db = str(tmp_path / "radar.db")
    _seed(subs_db, radar_db, verdicts={})
    ch = {"email": FileChannel(inbox="_none", outbox_dir=str(tmp_path / "outbox"))}
    rep = delivery.route_pending(ch, subs_path=subs_db, radar_path=radar_db)
    assert rep == []
    c = sqlite3.connect(subs_db); n = c.execute("SELECT COUNT(*) FROM deliveries").fetchone()[0]; c.close()
    assert n == 0
