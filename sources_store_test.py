import sources_store, sqlite3

def test_upsert_and_query_rss(tmp_path, monkeypatch):
    db = str(tmp_path / "subs.db")
    monkeypatch.setattr(sources_store, "SUBS", db)
    srcs = [
        {"domain": "dof.gob.mx", "name": "DOF", "tier": "official", "rss_url": ""},
        {"domain": "eleconomista.com.mx", "name": "El Eco", "tier": "authority",
         "rss_url": "https://www.eleconomista.com.mx/rss/home.xml"},
    ]
    sources_store.upsert_sources(srcs, "墨西哥")
    sources_store.upsert_sources(srcs, "墨西哥")          # 幂等
    feeds = sources_store.feeds_with_rss()
    assert len(feeds) == 1 and feeds[0]["domain"] == "eleconomista.com.mx"


def test_tiers_by_domain(tmp_path, monkeypatch):
    db = str(tmp_path / "subs.db")
    monkeypatch.setattr(sources_store, "SUBS", db)
    sources_store.upsert_sources(
        [{"domain": "a.com", "tier": "authority"}, {"domain": "b.com", "tier": "official"}], "墨西哥")
    out = sources_store.tiers_by_domain(["a.com", "b.com", "zzz.com"])
    assert out == {"a.com": "authority", "b.com": "official"}   # 未知域名不返回
    assert sources_store.tiers_by_domain([]) == {}
