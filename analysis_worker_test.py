import sqlite3, json
import analysis, analysis_worker


def _seed(tmp_path, summaries=("", ""), channel="email"):
    """建 subs.db + radar.db 最小夹具: 1 订阅 s1 匹配了 i1/i2(sub_items), radar 有对应 items。
    summaries: (i1摘要, i2摘要); 空串模拟入库时尚无中文摘要(待 ensure_summary 补)。"""
    subs_db = str(tmp_path / "subs.db"); radar_db = str(tmp_path / "radar.db")
    s = sqlite3.connect(subs_db)
    s.execute("CREATE TABLE subs(sub_id TEXT PRIMARY KEY, channel TEXT, user_addr TEXT, query_text TEXT, products TEXT)")
    s.execute("INSERT INTO subs VALUES('s1',?,'u@x','墨西哥 鞋类', ?)", (channel, json.dumps(["鞋类"], ensure_ascii=False)))
    s.execute("CREATE TABLE sub_items(sub_id TEXT, item_id TEXT, ts REAL, PRIMARY KEY(sub_id,item_id))")
    s.execute("INSERT INTO sub_items VALUES('s1','i1',1)")
    s.execute("INSERT INTO sub_items VALUES('s1','i2',2)")
    s.commit(); s.close()
    r = sqlite3.connect(radar_db)
    r.execute("CREATE TABLE items(item_id TEXT PRIMARY KEY, title TEXT, summary TEXT, recency TEXT, source_name TEXT, so_what TEXT, tags TEXT)")
    r.execute("INSERT INTO items(item_id,title,summary) VALUES('i1','T1',?)", (summaries[0],))
    r.execute("INSERT INTO items(item_id,title,summary) VALUES('i2','T2',?)", (summaries[1],))
    r.commit(); r.close()
    return subs_db, radar_db


def _wire(monkeypatch, subs_db, radar_db):
    """把 worker 与 analysis 两个模块的库路径都指到夹具。"""
    for mod in (analysis_worker, analysis):
        monkeypatch.setattr(mod, "SUBS", subs_db)
        monkeypatch.setattr(mod, "RADAR", radar_db)


def test_pending_subs_lists_unanalyzed_pairs(tmp_path, monkeypatch):
    subs_db, radar_db = _seed(tmp_path, summaries=("S1", "S2"))
    _wire(monkeypatch, subs_db, radar_db)
    pend = analysis_worker.pending_subs()
    assert len(pend) == 1
    sub_id, topic, iids = pend[0]
    assert sub_id == "s1" and topic == "墨西哥 鞋类"
    assert set(iids) == {"i1", "i2"}


def test_pending_subs_skips_non_email_channel(tmp_path, monkeypatch):
    subs_db, radar_db = _seed(tmp_path, summaries=("S1", "S2"), channel="wechat")
    _wire(monkeypatch, subs_db, radar_db)
    assert analysis_worker.pending_subs() == []      # 非 email 通道不进增量分析


def test_run_generates_analysis_end_to_end(tmp_path, monkeypatch):
    # 端到端: 新匹配(无摘要) -> ensure_summary 补摘要 -> build_item_analysis 生成 so_what/象限 -> 刷新关联/时间轴
    subs_db, radar_db = _seed(tmp_path, summaries=("", ""))
    _wire(monkeypatch, subs_db, radar_db)

    def fake_ensure(conn, iid):                       # 模拟中文摘要生成(写回 radar.db)
        conn.execute("UPDATE items SET summary=? WHERE item_id=?", ("摘要-" + iid, iid)); conn.commit()
    monkeypatch.setattr(analysis_worker, "ensure_summary", fake_ensure)

    interp_calls = []
    def fake_interpret(product, items):
        interp_calls.append([it["item_id"] for it in items])
        return [{"item_id": it["item_id"], "so_what": "sw-" + it["item_id"], "quadrant": "重要紧急"} for it in items]
    monkeypatch.setattr(analysis, "interpret_items", fake_interpret)
    corr_calls = []
    monkeypatch.setattr(analysis, "correlate_items", lambda topic, items: corr_calls.append(1) or {"decisions": [{"theme": "x"}]})
    monkeypatch.setattr(analysis, "timeline_items", lambda topic, items, today="": {"nodes": [{"title": "n"}]})

    st = analysis_worker.run()
    assert st == {"subs": 1, "items": 2, "analyzed": 2, "refreshed": 1}
    ana = analysis.get_item_analysis("s1")
    assert ana["i1"]["so_what"] == "sw-i1" and ana["i2"]["quadrant"] == "重要紧急"
    assert analysis.get_analysis("s1", "correlation") == {"decisions": [{"theme": "x"}]}
    assert len(corr_calls) == 1                        # 去抖: 该订阅本轮只刷新一次关联

    # 幂等: 再跑无待办 -> 不再 interpret、不再刷新
    interp_calls.clear(); corr_calls.clear()
    st2 = analysis_worker.run()
    assert st2 == {"subs": 0, "items": 0, "analyzed": 0, "refreshed": 0}
    assert interp_calls == [] and corr_calls == []


def test_run_retries_after_interpret_failure(tmp_path, monkeypatch):
    # 重试: 首轮 interpret 返回空(LLM 失败) -> 不写行 -> 次轮仍命中扫描 -> 补跑成功, 不丢条目
    subs_db, radar_db = _seed(tmp_path, summaries=("S1", "S2"))
    _wire(monkeypatch, subs_db, radar_db)
    monkeypatch.setattr(analysis_worker, "ensure_summary", lambda conn, iid: None)  # 已有摘要, 无需补
    # 不刷新关联(隔离本用例, 只验 per-item 重试)
    monkeypatch.setattr(analysis, "correlate_items", lambda *a, **k: {})
    monkeypatch.setattr(analysis, "timeline_items", lambda *a, **k: {})

    state = {"fail": True}
    def flaky_interpret(product, items):
        if state["fail"]:
            return []                                  # 首轮失败: 空结果
        return [{"item_id": it["item_id"], "so_what": "ok", "quadrant": "重要紧急"} for it in items]
    monkeypatch.setattr(analysis, "interpret_items", flaky_interpret)

    analysis_worker.run()
    assert analysis.get_item_analysis("s1") == {}      # 失败未写行
    assert len(analysis_worker.pending_subs()) == 1    # 仍待处理 -> 保证下轮重试

    state["fail"] = False
    analysis_worker.run()
    ana = analysis.get_item_analysis("s1")
    assert set(ana.keys()) == {"i1", "i2"}             # 补跑成功
    assert analysis_worker.pending_subs() == []        # 无残留


def test_run_limit_batches_subs(tmp_path, monkeypatch):
    # backfill 分批: limit 限制本轮处理的订阅数
    subs_db = str(tmp_path / "subs.db"); radar_db = str(tmp_path / "radar.db")
    s = sqlite3.connect(subs_db)
    s.execute("CREATE TABLE subs(sub_id TEXT PRIMARY KEY, channel TEXT, user_addr TEXT, query_text TEXT, products TEXT)")
    s.execute("CREATE TABLE sub_items(sub_id TEXT, item_id TEXT, ts REAL, PRIMARY KEY(sub_id,item_id))")
    for k in range(3):
        s.execute("INSERT INTO subs VALUES(?,?,?,?,?)", (f"s{k}", "email", "u@x", "topic", json.dumps([])))
        s.execute("INSERT INTO sub_items VALUES(?,?,?)", (f"s{k}", f"i{k}", k))
    s.commit(); s.close()
    r = sqlite3.connect(radar_db)
    r.execute("CREATE TABLE items(item_id TEXT PRIMARY KEY, title TEXT, summary TEXT, recency TEXT, source_name TEXT, so_what TEXT, tags TEXT)")
    for k in range(3):
        r.execute("INSERT INTO items(item_id,title,summary) VALUES(?,?,?)", (f"i{k}", f"T{k}", "S"))
    r.commit(); r.close()
    _wire(monkeypatch, subs_db, radar_db)
    assert len(analysis_worker.pending_subs(limit=2)) == 2
    assert len(analysis_worker.pending_subs()) == 3
