import sqlite3, json
import analysis, referee


def _fake_votes(votes):
    """构造 mock 的 ask_json: 按三裁判 prompt 里的独有标记路由到对应票。
    votes={"relevance":"kill|pass|None","freshness":..,"actionability":..}; None -> 返回 {} 模拟 LLM 失败/畸形。"""
    def fake(prompt, *a, **k):
        if "今天是" in prompt:               # 新鲜度 prompt 独有
            kind = "freshness"
        elif "so_what" in prompt:            # 可操作性 prompt 独有
            kind = "actionability"
        else:
            kind = "relevance"
        vv = votes[kind]
        if vv is None:
            return {}                        # 无有效票
        return {"vote": vv, "reason": kind[:6]}
    return fake


# ---------------- 投票聚合逻辑(纯函数, mock ask_json, 不落库) ----------------
def test_evaluate_two_kills_is_kill(monkeypatch):
    monkeypatch.setattr(referee, "ask_json",
                        _fake_votes({"relevance": "kill", "freshness": "kill", "actionability": "pass"}))
    v = referee.evaluate("LED照明灯具", {"title": "t", "summary": "s"})
    assert v["verdict"] == "kill" and v["kills"] == 2
    assert set(v["votes"]) == set(referee.JUDGES)          # 三票齐全, 带理由落库


def test_evaluate_one_kill_is_pass(monkeypatch):
    monkeypatch.setattr(referee, "ask_json",
                        _fake_votes({"relevance": "kill", "freshness": "pass", "actionability": "pass"}))
    v = referee.evaluate("LED照明灯具", {"title": "t", "summary": "s"})
    assert v["verdict"] == "pass" and v["kills"] == 1      # pass 需 ≥2 票 pass


def test_evaluate_all_pass(monkeypatch):
    monkeypatch.setattr(referee, "ask_json",
                        _fake_votes({"relevance": "pass", "freshness": "pass", "actionability": "pass"}))
    assert referee.evaluate("LED照明灯具", {"title": "t", "summary": "s"})["verdict"] == "pass"


def test_evaluate_invalid_vote_returns_none(monkeypatch):
    # 任一裁判无有效票(LLM 失败/畸形) -> None -> 上层不落库, 下轮重试(不锁定误判)
    monkeypatch.setattr(referee, "ask_json",
                        _fake_votes({"relevance": "pass", "freshness": None, "actionability": "kill"}))
    assert referee.evaluate("LED照明灯具", {"title": "t", "summary": "s"}) is None


# ---------------- 扫描 / 落库 / 幂等 / 重试(库夹具 + mock ask_json) ----------------
def _seed(tmp_path, channel="email", analyzed=(("i1", "sw1", "重要紧急"), ("i2", "sw2", "重要不紧急"))):
    """subs.db: 1 email 订阅 s1, sub_item_analysis 已有 analyzed 各条(分析完成); radar.db: 对应 items。"""
    subs_db = str(tmp_path / "subs.db"); radar_db = str(tmp_path / "radar.db")
    s = sqlite3.connect(subs_db)
    s.execute("CREATE TABLE subs(sub_id TEXT PRIMARY KEY, channel TEXT, user_addr TEXT, query_text TEXT, products TEXT)")
    s.execute("INSERT INTO subs VALUES('s1',?,'u@x','墨西哥 LED', ?)",
              (channel, json.dumps(["LED照明灯具"], ensure_ascii=False)))
    s.execute(analysis.ITEM_ANALYSIS_SCHEMA)
    for iid, sw, q in analyzed:
        s.execute("INSERT INTO sub_item_analysis VALUES('s1',?,?,?,?)", (iid, sw, q, 1.0))
    s.commit(); s.close()
    r = sqlite3.connect(radar_db)
    r.execute("CREATE TABLE items(item_id TEXT PRIMARY KEY, title TEXT, summary TEXT, recency TEXT, source_name TEXT, so_what TEXT, tags TEXT)")
    for iid, sw, q in analyzed:
        r.execute("INSERT INTO items(item_id,title,summary,recency,source_name,tags) VALUES(?,?,?,?,?,?)",
                  (iid, "T" + iid, "S" + iid, "2026-01-01", "DOF", "[]"))
    r.commit(); r.close()
    return subs_db, radar_db


def _wire(monkeypatch, subs_db, radar_db):
    monkeypatch.setattr(referee, "SUBS", subs_db)
    monkeypatch.setattr(referee, "RADAR", radar_db)


def test_pending_lists_analyzed_unjudged(tmp_path, monkeypatch):
    subs_db, radar_db = _seed(tmp_path)
    _wire(monkeypatch, subs_db, radar_db)
    pend = referee.pending()
    assert len(pend) == 1
    sub_id, product, items = pend[0]
    assert sub_id == "s1" and product == "LED照明灯具"
    assert {i[0] for i in items} == {"i1", "i2"}


def test_pending_skips_non_email(tmp_path, monkeypatch):
    subs_db, radar_db = _seed(tmp_path, channel="wechat")
    _wire(monkeypatch, subs_db, radar_db)
    assert referee.pending() == []


def test_pending_skips_already_judged(tmp_path, monkeypatch):
    subs_db, radar_db = _seed(tmp_path)
    _wire(monkeypatch, subs_db, radar_db)
    c = sqlite3.connect(subs_db)                          # i1 已判过 -> 扫描只剩 i2
    c.execute(referee.REFEREE_SCHEMA)
    c.execute("INSERT INTO referee_verdicts VALUES('s1','i1','pass','{}',1.0)")
    c.commit(); c.close()
    pend = referee.pending()
    assert len(pend) == 1 and {i[0] for i in pend[0][2]} == {"i2"}


def test_run_persists_and_idempotent(tmp_path, monkeypatch):
    subs_db, radar_db = _seed(tmp_path)
    _wire(monkeypatch, subs_db, radar_db)
    monkeypatch.setattr(referee, "ask_json",
                        _fake_votes({"relevance": "pass", "freshness": "pass", "actionability": "pass"}))
    st = referee.run()
    assert st == {"subs": 1, "items": 2, "pass": 2, "kill": 0}
    c = sqlite3.connect(subs_db)
    rows = dict(c.execute("SELECT item_id, verdict FROM referee_verdicts").fetchall())
    votes = json.loads(c.execute("SELECT votes_json FROM referee_verdicts WHERE item_id='i1'").fetchone()[0])
    c.close()
    assert rows == {"i1": "pass", "i2": "pass"}
    assert set(votes) == set(referee.JUDGES)              # 三票理由落库
    # 幂等: 已判无待办 -> 再跑不再判
    assert referee.pending() == []
    st2 = referee.run()
    assert st2 == {"subs": 0, "items": 0, "pass": 0, "kill": 0}


def test_run_kill_persists(tmp_path, monkeypatch):
    subs_db, radar_db = _seed(tmp_path)
    _wire(monkeypatch, subs_db, radar_db)
    monkeypatch.setattr(referee, "ask_json",
                        _fake_votes({"relevance": "kill", "freshness": "kill", "actionability": "kill"}))
    st = referee.run()
    assert st == {"subs": 1, "items": 2, "pass": 0, "kill": 2}
    c = sqlite3.connect(subs_db)
    verdicts = {r[0] for r in c.execute("SELECT DISTINCT verdict FROM referee_verdicts").fetchall()}
    c.close()
    assert verdicts == {"kill"}


def test_run_retries_after_undecided(tmp_path, monkeypatch):
    # 首轮某裁判无有效票 -> evaluate=None -> 不落库 -> 仍待处理 -> 次轮补判
    subs_db, radar_db = _seed(tmp_path)
    _wire(monkeypatch, subs_db, radar_db)
    state = {"bad": True}

    def flaky(prompt, *a, **k):
        if state["bad"]:
            return {}                                    # 全裁判失败
        return {"vote": "pass", "reason": "ok"}
    monkeypatch.setattr(referee, "ask_json", flaky)

    referee.run()
    pend = referee.pending()
    assert len(pend) == 1 and {i[0] for i in pend[0][2]} == {"i1", "i2"}   # 未落库, 仍待判

    state["bad"] = False
    referee.run()
    assert referee.pending() == []                       # 补判成功, 无残留
