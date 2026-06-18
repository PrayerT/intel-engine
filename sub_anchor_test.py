#!/usr/bin/env python3
"""Task 1: subs 表持久化订阅锚点 — 单测。"""
import json, sqlite3, sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pipeline


def test_merge_discoveries_unions_queries():
    discs = [
        {"region": "墨西哥", "sources": [], "candidates": [], "products": ["LED灯"], "queries": ["q1", "q2"]},
        {"region": "墨西哥", "sources": [], "candidates": [], "products": ["灯具"], "queries": ["q2", "q3"]},
    ]
    m = pipeline._merge_discoveries(discs)
    assert m["products"] == ["LED灯", "灯具"]
    assert m["queries"] == ["q1", "q2", "q3"]      # 去重保序


def test_merge_discoveries_no_queries():
    """无 queries 字段时返回空列表，不报错。"""
    discs = [
        {"region": "巴西", "sources": [], "candidates": [], "products": ["鞋类"]},
    ]
    m = pipeline._merge_discoveries(discs)
    assert m["products"] == ["鞋类"]
    assert m["queries"] == []


def test_engine_subs_schema_has_anchor_columns(tmp_path):
    """engine.SUBS_SCHEMA 建表后，subs 表含 products/prod_emb/queries 列。"""
    from engine import SUBS_SCHEMA, SUBS_MIGRATE
    db = str(tmp_path / "subs.db")
    c = sqlite3.connect(db)
    c.executescript(SUBS_SCHEMA)
    for col in SUBS_MIGRATE:
        try:
            c.execute(f"ALTER TABLE subs ADD COLUMN {col}")
            c.commit()
        except sqlite3.OperationalError:
            pass
    cols = [r[1] for r in c.execute("PRAGMA table_info(subs)").fetchall()]
    c.close()
    assert "products" in cols, f"缺 products 列, 现有列: {cols}"
    assert "prod_emb" in cols, f"缺 prod_emb 列, 现有列: {cols}"
    assert "queries" in cols, f"缺 queries 列, 现有列: {cols}"


def test_populate_sub_persists_anchor(tmp_path, monkeypatch):
    """populate_sub 执行后 subs 表写入 products/prod_emb/queries。"""
    radar_db = str(tmp_path / "radar.db")
    subs_db = str(tmp_path / "subs.db")

    # 预建 subs 行
    from engine import SUBS_SCHEMA, SUBS_MIGRATE, _harden
    c = _harden(sqlite3.connect(subs_db, timeout=30))
    c.executescript(SUBS_SCHEMA)
    for col in SUBS_MIGRATE:
        try:
            c.execute(f"ALTER TABLE subs ADD COLUMN {col}")
            c.commit()
        except sqlite3.OperationalError:
            pass
    import hashlib
    sub_id = hashlib.md5(b"email:test@x.com").hexdigest()[:12]
    c.execute("INSERT OR REPLACE INTO subs(sub_id,channel,user_addr,regions,keywords,query_text,emb) VALUES(?,?,?,?,?,?,?)",
              (sub_id, "email", "test@x.com", "[]", "[]", "墨西哥 LED灯", "[]"))
    c.commit(); c.close()

    # monkeypatch 所有外部依赖
    # pipeline 通过 from X import Y 绑定到自身命名空间，需直接 patch pipeline.<name>
    monkeypatch.setattr(pipeline, "RADAR", radar_db)
    monkeypatch.setattr(pipeline, "SUBS", subs_db)

    # embed 在 pipeline 中通过 engine.embed 调用，需 patch engine 模块
    import engine as engine_mod
    monkeypatch.setattr(engine_mod, "embed", lambda text: [0.1, 0.2])
    # pipeline 还直接 from engine import embed，所以同时 patch pipeline.embed
    monkeypatch.setattr(pipeline, "embed", lambda text: [0.1, 0.2])

    # discover_sources / crawl_discovered 在 pipeline 命名空间已绑定
    monkeypatch.setattr(pipeline, "discover_sources",
                        lambda q: {"region": "墨西哥", "sources": [], "candidates": [],
                                   "products": ["LED灯"], "queries": ["arancel LED", "NOM LED"]})
    monkeypatch.setattr(pipeline, "crawl_discovered", lambda sources, query, region, **kw: [])

    # expand_keywords / crawl_for_keywords 在 pipeline 命名空间已绑定
    monkeypatch.setattr(pipeline, "expand_keywords", lambda q: (["LED arancel"], None))
    monkeypatch.setattr(pipeline, "crawl_for_keywords", lambda queries, **kw: [])

    # ingest_items 在 pipeline 命名空间已绑定
    monkeypatch.setattr(pipeline, "ingest_items", lambda store, raws: len(raws))

    monkeypatch.setattr(pipeline, "_relevance_filter", lambda raws, prod_embs: (raws, 0))
    monkeypatch.setattr(pipeline, "_record_sub_items", lambda email, raws: None)

    pipeline.populate_sub("test@x.com", "墨西哥 LED灯")

    c2 = sqlite3.connect(subs_db)
    row = c2.execute("SELECT products, prod_emb, queries FROM subs WHERE user_addr='test@x.com'").fetchone()
    c2.close()
    assert row is not None, "找不到订阅行"
    prods = json.loads(row[0]) if row[0] else None
    queries = json.loads(row[2]) if row[2] else None
    assert prods == ["LED灯"], f"products 应为 ['LED灯'], 实为 {prods}"
    assert queries == ["arancel LED", "NOM LED"], f"queries 不符, 实为 {queries}"
