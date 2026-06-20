# ingest_daemon_test.py
import ingest_daemon, backends, ingest as ingest_mod
def test_process_and_route_gates_and_routes(monkeypatch):
    calls = {"classify": 0, "matched": []}
    monkeypatch.setattr(backends, "classify_trade",
        lambda t, s="": (calls.__setitem__("classify", calls["classify"]+1) or
                         {"is_trade": "LED" in t, "title_zh": t, "category": "关税",
                          "importance": "high", "urgency": "high", "scope": "vertical"}))
    monkeypatch.setattr(ingest_daemon, "_already_have", lambda iid: False)
    monkeypatch.setattr(ingest_daemon, "_ingest_one", lambda raw: [0.1, 0.2])   # 返回 item_emb
    monkeypatch.setattr(ingest_daemon, "match_item_to_subs", lambda raw, emb: calls["matched"].append(raw["title_zh"]) or 1)
    raws = [{"title": "LED灯进口新规", "body": "...", "source_url": "u1"},
            {"title": "鞋类反倾销", "body": "...", "source_url": "u2"}]
    ingest_daemon.process_and_route(raws)
    assert calls["matched"] == ["LED灯进口新规"]    # 只有 is_trade 的被路由

def test_layer_rss_fetches_each_feed(monkeypatch):
    import ingest_daemon, sources_store, crawl
    monkeypatch.setattr(sources_store, "feeds_with_rss",
        lambda: [{"domain": "a.com", "rss_url": "http://a/feed", "region": "墨西哥", "name": "A"}])
    monkeypatch.setattr(ingest_daemon, "http_get", lambda u, **k: "<rss>...</rss>")
    monkeypatch.setattr(crawl, "_parse_rss", lambda xml: [{"url": "http://a/x", "title": "LED新规", "date": "", "source_name": "A"}])
    seen = []
    monkeypatch.setattr(ingest_daemon, "process_and_route", lambda items: seen.extend(items) or 0)
    ingest_daemon.layer_rss()
    assert seen and seen[0]["title"] == "LED新规" and seen[0]["region"] == "墨西哥"

def test_due():
    import ingest_daemon
    assert ingest_daemon._due(0, 1200, 1500) is True       # 超过间隔
    assert ingest_daemon._due(1000, 1200, 1500) is False   # 未到

def test_raw_from_classified_adds_credibility_tag():
    import ingest_daemon
    it = {"tier": "official", "title": "T", "url": "http://x", "source_name": "DOF"}
    cls = {"category": "关税", "title_zh": "关税新规", "importance": "high", "urgency": "high", "scope": "vertical"}
    raw = ingest_daemon._raw_from_classified(it, cls)
    assert "可信度:官方" in raw["tags"]
    assert "象限:重要紧急" in raw["tags"]

def test_raw_from_classified_no_tier_skips_cred():
    import ingest_daemon
    it = {"title": "T", "url": "http://x"}
    cls = {"category": "关税", "title_zh": "x", "importance": "low", "urgency": "low", "scope": "vertical"}
    raw = ingest_daemon._raw_from_classified(it, cls)
    assert not any(t.startswith("可信度:") for t in raw["tags"])
