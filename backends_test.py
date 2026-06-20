import backends


def test_interpret_items_maps_seq_to_id(monkeypatch):
    items = [{"item_id": "aaa", "title": "T1", "summary": "S1"},
             {"item_id": "bbb", "title": "T2", "summary": "S2"}]
    monkeypatch.setattr(backends, "ask_json", lambda *a, **k: {"interpretations": [
        {"item": 2, "so_what": "对你重要", "quadrant": "重要紧急"},
        {"item": 1, "so_what": "弱相关", "quadrant": "乱写"},
        {"item": 9, "so_what": "越界", "quadrant": "重要紧急"}]})
    out = backends.interpret_items("墨西哥 鞋类", items)
    by = {r["item_id"]: r for r in out}
    assert set(by) == {"aaa", "bbb"}                       # 越界序号 9 被丢弃
    assert by["bbb"]["so_what"] == "对你重要" and by["bbb"]["quadrant"] == "重要紧急"
    assert by["aaa"]["quadrant"] == ""                     # 非法象限被剔除
