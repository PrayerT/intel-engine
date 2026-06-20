import engine, backends, sqlite3, json


def test_ensure_summary_preserves_cred_and_quad_tags(tmp_path, monkeypatch):
    db = str(tmp_path / "radar.db")
    c = sqlite3.connect(db); c.executescript(engine.ITEMS_SCHEMA)
    c.execute("INSERT INTO items(item_id,title,summary,tags,raw) VALUES(?,?,?,?,?)",
              ("x1", "旧标题", "", json.dumps(["关税", "可信度:官方", "象限:重要紧急"], ensure_ascii=False), "正文" * 50))
    c.commit()
    monkeypatch.setattr(backends, "summarize",
                        lambda *a, **k: {"summary_zh": "新摘要", "title_zh": "新标题", "category": "海关", "tags": ["RFC"]})
    engine.ensure_summary(c, "x1")
    tags = json.loads(c.execute("SELECT tags FROM items WHERE item_id='x1'").fetchone()[0])
    c.close()
    assert "可信度:官方" in tags and "象限:重要紧急" in tags     # 原标签保留
    assert "海关" in tags                                        # 新分类并入


def test_ensure_summary_fetches_body_when_missing(tmp_path, monkeypatch):
    db = str(tmp_path / "radar.db")
    c = sqlite3.connect(db); c.executescript(engine.ITEMS_SCHEMA)
    c.execute("INSERT INTO items(item_id,title,summary,raw,source_url,tags) VALUES(?,?,?,?,?,?)",
              ("y1", "标题", "", "", "https://x/a", json.dumps(["税务"], ensure_ascii=False)))
    c.commit()
    monkeypatch.setattr(engine, "_fetch_article_body", lambda url: "抓回来的正文" * 30)
    monkeypatch.setattr(backends, "summarize", lambda *a, **k: {"summary_zh": "新摘要", "title_zh": "T", "category": "税务", "tags": []})
    out = engine.ensure_summary(c, "y1")
    assert out == "新摘要"                                       # 无 raw 时抓正文后能摘要
    assert (c.execute("SELECT raw FROM items WHERE item_id='y1'").fetchone()[0] or "")   # 抓回正文已缓存
    c.close()


def test_ensure_summary_no_body_no_url_gives_up(tmp_path, monkeypatch):
    db = str(tmp_path / "radar.db")
    c = sqlite3.connect(db); c.executescript(engine.ITEMS_SCHEMA)
    c.execute("INSERT INTO items(item_id,title,summary,raw,source_url) VALUES('z1','t','','','')")
    c.commit()
    monkeypatch.setattr(engine, "_fetch_article_body", lambda url: "")
    assert engine.ensure_summary(c, "z1") == ""                 # 抓不到正文 -> 不强摘
    c.close()
