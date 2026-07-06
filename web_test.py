import web, sqlite3


def test_tier_zh_for_source(tmp_path, monkeypatch):
    db = str(tmp_path / "subs.db")
    c = sqlite3.connect(db)
    c.execute("CREATE TABLE monitored_sources(domain TEXT PRIMARY KEY, name TEXT, tier TEXT, "
              "region TEXT, rss_url TEXT, alive INTEGER, last_seen REAL)")
    c.execute("INSERT INTO monitored_sources(domain,tier) VALUES('eleconomista.com.mx','authority')")
    c.commit(); c.close()
    monkeypatch.setattr(web, "SUBS_DB", db)
    assert web._tier_zh_for_source("https://www.eleconomista.com.mx/n/1") == "权威"  # monitored_sources 命中(LLM判的tier)
    assert web._tier_zh_for_source("https://www.dof.gob.mx/nota.php?x=1") == ""      # 不再盲猜 gov, 未入库 -> 空
    assert web._tier_zh_for_source("https://unknown-blog.com/a") == ""              # 未知 -> 空(上层默认地方)


def test_seen_roundtrip(tmp_path, monkeypatch):
    db = str(tmp_path / "subs.db")
    c = sqlite3.connect(db)
    c.execute("CREATE TABLE sub_seen(sub_id TEXT PRIMARY KEY, ts REAL)")
    c.commit(); c.close()
    monkeypatch.setattr(web, "SUBS_DB", db)
    assert web.get_seen("s1") is None          # 无行 → None
    web.set_seen("s1", 1000.0)
    assert web.get_seen("s1") == 1000.0
    web.set_seen("s1", 2000.0)                  # 幂等覆盖
    assert web.get_seen("s1") == 2000.0


def test_new_and_age():
    item_ts = {"a": 1000.0, "b": 2000.0, "c": None}
    now = 1000.0 + 3 * 86400          # a 距今 3 天
    out, cnt = web._new_and_age(item_ts, prev=1500.0, now=now)
    assert out["b"]["isNew"] is True   # ts 2000 > prev 1500
    assert out["a"]["isNew"] is False  # ts 1000 <= prev 1500
    assert out["a"]["ageDays"] == 3
    assert out["c"]["isNew"] is False and out["c"]["ageDays"] == 0  # ts 空容错
    assert cnt == 1


def test_new_and_age_first_visit_no_new():
    item_ts = {"a": 1000.0, "b": 2000.0}
    out, cnt = web._new_and_age(item_ts, prev=None, now=3000.0)   # 首访 prev=None
    assert cnt == 0 and all(not v["isNew"] for v in out.values())
    assert all(v["ageDays"] == 0 for v in out.values())

def test_admin_authorized(monkeypatch):
    monkeypatch.delenv("ADMIN_TOKEN", raising=False)
    assert web._admin_authorized("whatever") is False  # 未配置 ADMIN_TOKEN -> fail closed, 一律拒绝
    assert web._admin_authorized("") is False

    monkeypatch.setenv("ADMIN_TOKEN", "s3cr3t")
    assert web._admin_authorized("s3cr3t") is True
    assert web._admin_authorized("wrong") is False
    assert web._admin_authorized("") is False


def test_fmt_ago():
    now = 1_000_000.0
    assert web._fmt_ago(None, now) == "监测中"
    assert web._fmt_ago(now - 30, now) == "刚刚"
    assert web._fmt_ago(now - 120, now) == "2 分钟前"
    assert web._fmt_ago(now - 7200, now) == "2 小时前"
    assert web._fmt_ago(now - 2 * 86400, now) == "2 天前"
