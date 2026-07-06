# ingest_daemon_test.py
import ingest_daemon, backends, ingest as ingest_mod
def test_process_and_route_gates_and_routes(monkeypatch, tmp_path):
    monkeypatch.setattr(ingest_daemon, "SEEN", str(tmp_path / "seen.db"))   # 负缓存隔离, 不污染真实 seen.db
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

def test_rejected_url_not_reclassified_on_second_poll(monkeypatch, tmp_path):
    # 负缓存: 被拒条目第二次轮询命中缓存, 不得再送 classify_trade(省 LLM 成本)
    monkeypatch.setattr(ingest_daemon, "SEEN", str(tmp_path / "seen.db"))
    calls = {"classify": 0}
    monkeypatch.setattr(backends, "classify_trade",
        lambda t, s="": (calls.__setitem__("classify", calls["classify"]+1) or
                         {"is_trade": False, "title_zh": t, "category": "",
                          "importance": "low", "urgency": "low", "scope": "vertical"}))
    monkeypatch.setattr(ingest_daemon, "_already_have", lambda iid: False)
    items = [{"title": "无关体育新闻", "body": "...", "url": "http://x/reject"}]
    ingest_daemon.process_and_route(items)     # 首轮: classify 一次并记 reject
    ingest_daemon.process_and_route(items)     # 次轮: 命中负缓存, 不再 classify
    assert calls["classify"] == 1

def test_accept_only_recorded_after_successful_ingest(monkeypatch, tmp_path):
    # 入库失败(emb=None)不得写 accept 负缓存, 否则瞬时失败会永久丢弃该条 -> 下一轮应重试
    monkeypatch.setattr(ingest_daemon, "SEEN", str(tmp_path / "seen.db"))
    calls = {"classify": 0}
    monkeypatch.setattr(backends, "classify_trade",
        lambda t, s="": (calls.__setitem__("classify", calls["classify"]+1) or
                         {"is_trade": True, "title_zh": t, "category": "关税",
                          "importance": "high", "urgency": "high", "scope": "vertical"}))
    monkeypatch.setattr(ingest_daemon, "_already_have", lambda iid: False)
    monkeypatch.setattr(ingest_daemon, "_ingest_one", lambda raw: None)   # 模拟入库失败
    monkeypatch.setattr(ingest_daemon, "match_item_to_subs", lambda raw, emb: 0)
    items = [{"title": "LED灯进口新规", "body": "...", "url": "http://x/accept"}]
    ingest_daemon.process_and_route(items)
    ingest_daemon.process_and_route(items)
    assert calls["classify"] == 2              # 未落 accept 缓存 -> 允许重试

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

def test_deliver_routes(monkeypatch):
    import ingest_daemon, delivery
    seen = {}
    monkeypatch.setattr(delivery, "route_pending", lambda ch, **k: (seen.__setitem__("ch", ch), [("s1", 2)])[1])
    old = ingest_daemon.CHANNELS
    ingest_daemon.CHANNELS = None                  # 重置惰性单例
    try:
        rep = ingest_daemon._deliver()
        assert rep == [("s1", 2)]
        assert "email" in seen["ch"]               # 注册了 email 通道
    finally:
        ingest_daemon.CHANNELS = old

def test_tick_delivers_after_each_due_layer(monkeypatch):
    import ingest_daemon
    calls = []
    monkeypatch.setattr(ingest_daemon, "layer_rss", lambda: calls.append("rss"))
    monkeypatch.setattr(ingest_daemon, "layer_official", lambda: calls.append("official"))
    monkeypatch.setattr(ingest_daemon, "_deliver", lambda: calls.append("deliver"))
    monkeypatch.setattr(ingest_daemon, "_analyze", lambda: calls.append("analyze"))
    monkeypatch.setattr(ingest_daemon, "_referee", lambda: calls.append("referee"))
    monkeypatch.setattr(ingest_daemon, "_alert", lambda: calls.append("alert"))
    last = ingest_daemon._tick({"rss": 0.0, "official": 0.0, "analysis": 0.0}, 9999.0)   # 三层都 due
    assert calls == ["rss", "deliver", "official", "deliver", "analyze", "referee", "alert"]  # 分析→红方→即时提醒
    assert last["rss"] == 9999.0 and last["official"] == 9999.0 and last["analysis"] == 9999.0

def test_tick_missing_analysis_key_defaults(monkeypatch):
    # 兜底: 旧 last(无 analysis 键)不得 KeyError; 分析层用 .get 默认 0.0 -> due 即跑
    import ingest_daemon
    calls = []
    monkeypatch.setattr(ingest_daemon, "layer_rss", lambda: None)
    monkeypatch.setattr(ingest_daemon, "layer_official", lambda: None)
    monkeypatch.setattr(ingest_daemon, "_deliver", lambda: None)
    monkeypatch.setattr(ingest_daemon, "_analyze", lambda: calls.append("analyze"))
    monkeypatch.setattr(ingest_daemon, "_referee", lambda: calls.append("referee"))
    monkeypatch.setattr(ingest_daemon, "_alert", lambda: calls.append("alert"))
    last = ingest_daemon._tick({"rss": 9999.0, "official": 9999.0}, 9999.0)   # 仅分析 due
    assert calls == ["analyze", "referee", "alert"] and last["analysis"] == 9999.0

def test_tick_skips_not_due(monkeypatch):
    import ingest_daemon
    calls = []
    monkeypatch.setattr(ingest_daemon, "layer_rss", lambda: calls.append("rss"))
    monkeypatch.setattr(ingest_daemon, "layer_official", lambda: calls.append("official"))
    monkeypatch.setattr(ingest_daemon, "_deliver", lambda: calls.append("deliver"))
    monkeypatch.setattr(ingest_daemon, "_analyze", lambda: calls.append("analyze"))
    monkeypatch.setattr(ingest_daemon, "_referee", lambda: calls.append("referee"))
    monkeypatch.setattr(ingest_daemon, "_alert", lambda: calls.append("alert"))
    last = ingest_daemon._tick({"rss": 9000.0, "official": 9000.0, "analysis": 9000.0}, 9100.0)   # 都未到间隔
    assert calls == []
    assert last["rss"] == 9000.0 and last["official"] == 9000.0 and last["analysis"] == 9000.0
