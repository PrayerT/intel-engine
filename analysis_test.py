import analysis, sqlite3, json


def _seed(subs_db, radar_db):
    s = sqlite3.connect(subs_db)
    s.execute("CREATE TABLE subs(sub_id TEXT PRIMARY KEY, channel TEXT, user_addr TEXT, query_text TEXT, products TEXT)")
    s.execute("INSERT INTO subs VALUES('s1','email','u@x','墨西哥 鞋类', ?)", (json.dumps(["鞋类"], ensure_ascii=False),))
    s.execute("CREATE TABLE sub_items(sub_id TEXT, item_id TEXT, ts REAL, PRIMARY KEY(sub_id,item_id))")
    s.execute("INSERT INTO sub_items VALUES('s1','i1',0)")
    s.execute("INSERT INTO sub_items VALUES('s1','i2',0)")
    s.commit(); s.close()
    r = sqlite3.connect(radar_db)
    r.execute("CREATE TABLE items(item_id TEXT PRIMARY KEY, title TEXT, summary TEXT, recency TEXT, source_name TEXT, so_what TEXT, tags TEXT)")
    r.execute("INSERT INTO items(item_id,title,summary) VALUES('i1','T1','S1')")
    r.execute("INSERT INTO items(item_id,title,summary) VALUES('i2','T2','S2')")
    r.commit(); r.close()


def test_build_item_analysis_writes_and_is_incremental(tmp_path, monkeypatch):
    subs_db = str(tmp_path / "subs.db"); radar_db = str(tmp_path / "radar.db")
    _seed(subs_db, radar_db)
    monkeypatch.setattr(analysis, "SUBS", subs_db)
    monkeypatch.setattr(analysis, "RADAR", radar_db)
    calls = []
    def fake_interpret(product, items):
        assert product == "鞋类"                                    # 取自 subs.products
        calls.append([it["item_id"] for it in items])
        return [{"item_id": it["item_id"], "so_what": "sw-" + it["item_id"], "quadrant": "重要紧急"} for it in items]
    monkeypatch.setattr(analysis, "interpret_items", fake_interpret)
    analysis.build_item_analysis("s1")
    ana = analysis.get_item_analysis("s1")
    assert ana["i1"]["so_what"] == "sw-i1" and ana["i2"]["quadrant"] == "重要紧急"
    assert len(calls) == 1 and set(calls[0]) == {"i1", "i2"}
    analysis.build_item_analysis("s1")                              # 第二次: 无新条目
    assert len(calls) == 1                                          # 增量, 不再调用


def test_build_refresh_recomputes_correlation(tmp_path, monkeypatch):
    subs_db = str(tmp_path / "subs.db"); radar_db = str(tmp_path / "radar.db")
    _seed(subs_db, radar_db)
    monkeypatch.setattr(analysis, "SUBS", subs_db)
    monkeypatch.setattr(analysis, "RADAR", radar_db)
    monkeypatch.setattr(analysis, "interpret_items", lambda p, items: [])   # 隔离 per-item
    corr = []
    monkeypatch.setattr(analysis, "correlate_items", lambda topic, items: corr.append(1) or {"decisions": [{"n": len(corr)}]})
    monkeypatch.setattr(analysis, "timeline_items", lambda topic, items, today="": {"nodes": [{"t": "n"}]})
    analysis.build("s1", "墨西哥 鞋类")                             # 首算 -> 缓存
    assert len(corr) == 1
    analysis.build("s1", "墨西哥 鞋类")                             # refresh=False 默认: 命中缓存, 不重算
    assert len(corr) == 1
    analysis.build("s1", "墨西哥 鞋类", refresh=True)               # refresh: 强制重算合并新情报
    assert len(corr) == 2
    assert analysis.get_analysis("s1", "correlation") == {"decisions": [{"n": 2}]}
