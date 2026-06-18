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
