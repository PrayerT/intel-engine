import sqlite3
import web

def test_subs_has_sentences_column(monkeypatch, tmp_path):
    monkeypatch.setattr(web, "DB", str(tmp_path / "radar.db"))
    monkeypatch.setattr(web, "SUBS_DB", str(tmp_path / "subs.db"))
    # 预建一张旧版 subs(无 sentences 列),验证迁移会补列
    c = sqlite3.connect(str(tmp_path / "subs.db"))
    c.execute("CREATE TABLE subs(sub_id TEXT PRIMARY KEY, channel TEXT, user_addr TEXT, query_text TEXT)")
    c.commit(); c.close()
    web._ensure_schema()
    c = sqlite3.connect(str(tmp_path / "subs.db"))
    cols = [r[1] for r in c.execute("PRAGMA table_info(subs)").fetchall()]
    c.close()
    assert "sentences" in cols
