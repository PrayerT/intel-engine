import web, sqlite3


def test_tier_zh_for_source(tmp_path, monkeypatch):
    db = str(tmp_path / "subs.db")
    c = sqlite3.connect(db)
    c.execute("CREATE TABLE monitored_sources(domain TEXT PRIMARY KEY, name TEXT, tier TEXT, "
              "region TEXT, rss_url TEXT, alive INTEGER, last_seen REAL)")
    c.execute("INSERT INTO monitored_sources(domain,tier) VALUES('eleconomista.com.mx','authority')")
    c.commit(); c.close()
    monkeypatch.setattr(web, "SUBS_DB", db)
    assert web._tier_zh_for_source("https://www.dof.gob.mx/nota.php?x=1") == "官方"   # gov 启发式
    assert web._tier_zh_for_source("https://www.eleconomista.com.mx/n/1") == "权威"  # 域名命中
    assert web._tier_zh_for_source("https://unknown-blog.com/a") == ""              # 未知 -> 空(上层默认地方)
