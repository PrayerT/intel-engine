# region_split_test.py
import backends
import web, sqlite3, json

def test_save_sub_regions_list(monkeypatch, tmp_path):
    monkeypatch.setattr(web, "DB", str(tmp_path / "radar.db"))
    monkeypatch.setattr(web, "SUBS_DB", str(tmp_path / "subs.db"))
    monkeypatch.setattr(web, "embed", lambda *a, **k: [0.0])
    web._ensure_schema()
    web.save_sub("u@x.com", ["美国", "墨西哥"], ["我想把手冲咖啡器具出口到美国"])
    c = sqlite3.connect(str(tmp_path / "subs.db"))
    row = c.execute("SELECT regions FROM subs WHERE user_addr='u@x.com'").fetchone()
    c.close()
    assert json.loads(row[0]) == ["美国", "墨西哥"]

def test_save_sub_regions_str_backcompat(monkeypatch, tmp_path):
    monkeypatch.setattr(web, "DB", str(tmp_path / "radar.db"))
    monkeypatch.setattr(web, "SUBS_DB", str(tmp_path / "subs.db"))
    monkeypatch.setattr(web, "embed", lambda *a, **k: [0.0])
    web._ensure_schema()
    web.save_sub("u2@x.com", "美国", ["x"])      # 旧式传字符串仍可用
    c = sqlite3.connect(str(tmp_path / "subs.db"))
    row = c.execute("SELECT regions FROM subs WHERE user_addr='u2@x.com'").fetchone()
    c.close()
    assert json.loads(row[0]) == ["美国"]

def test_analyze_demand_kind_and_country_codes(monkeypatch):
    canned = {
        "roots": ["手冲咖啡器具", "美国"],
        "groups": [
            {"root": "手冲咖啡器具", "kind": "product", "rings": [["滤杯", "V60"]], "blindspots": []},
            {"root": "美国", "kind": "region", "rings": [["FDA", "关税"]],
             "blindspots": ["FCC"], "country_codes": ["US", "us", "x"]},
        ],
    }
    monkeypatch.setattr(backends, "ask_tool", lambda *a, **k: canned)
    out = backends.analyze_demand("我想把手冲咖啡器具出口到美国", region="美国")
    g = {x["root"]: x for x in out["groups"]}
    assert g["手冲咖啡器具"]["kind"] == "product"
    assert "country_codes" not in g["手冲咖啡器具"]
    assert g["美国"]["kind"] == "region"
    assert g["美国"]["country_codes"] == ["us"]      # US→us,去重,丢弃非2位
    assert g["美国"]["rings"] == [["FDA", "关税"]]

def test_analyze_demand_default_kind_product(monkeypatch):
    canned = {"roots": ["鞋子"], "groups": [{"root": "鞋子", "rings": [["运动鞋"]], "blindspots": []}]}
    monkeypatch.setattr(backends, "ask_tool", lambda *a, **k: canned)
    out = backends.analyze_demand("做鞋", region="墨西哥")
    assert out["groups"][0]["kind"] == "product"   # 缺 kind 默认 product

def test_analyze_demand_empty_region_ok(monkeypatch):
    canned = {"roots": ["鞋子"], "groups": [{"root": "鞋子", "kind": "product", "rings": [["运动鞋"]], "blindspots": []}]}
    monkeypatch.setattr(backends, "ask_tool", lambda *a, **k: canned)
    out = backends.analyze_demand("做鞋")   # region 缺省="" → prompt 填"未指定",不崩
    assert out["groups"][0]["root"] == "鞋子"

def test_resolve_region_explicit(monkeypatch):
    monkeypatch.setattr(backends, "ask_tool",
                        lambda *a, **k: {"has_region": True, "regions": ["美国"], "country_codes": ["US"]})
    out = backends.resolve_region("把手冲咖啡器具卖到美国", [])
    assert out["source"] == "explicit"
    assert out["regions"] == ["美国"]
    assert out["region"] == "美国"            # 兼容字段=首个
    assert out["country_codes"] == ["us"]
    assert out["suggestions"] == []

def test_resolve_region_explicit_multi(monkeypatch):
    monkeypatch.setattr(backends, "ask_tool",
                        lambda *a, **k: {"has_region": True, "regions": ["意大利", "美国", "意大利"]})
    out = backends.resolve_region("把手工皮具卖到意大利和美国", [])
    assert out["source"] == "explicit"
    assert out["regions"] == ["意大利", "美国"]   # 多地区, 去重保序
    assert out["region"] == "意大利"

def test_resolve_region_needs_completion(monkeypatch):
    monkeypatch.setattr(backends, "ask_tool",
                        lambda *a, **k: {"has_region": False, "suggestions": ["美国", "欧盟"]})
    out = backends.resolve_region("我想做手冲咖啡器具", ["墨西哥"])
    assert out["source"] == "needs_completion"
    assert out["regions"] == []
    assert out["region"] == ""
    assert out["suggestions"][0] == "墨西哥"     # 已知市场置顶
    assert "美国" in out["suggestions"]

def test_rewrite_with_region(monkeypatch):
    monkeypatch.setattr(backends, "ask_tool",
                        lambda *a, **k: {"sentence": "我想把手冲咖啡器具出口到美国"})
    assert backends.rewrite_with_region("我想做手冲咖啡器具", "美国") == "我想把手冲咖啡器具出口到美国"

def test_rewrite_with_region_no_region_returns_original(monkeypatch):
    monkeypatch.setattr(backends, "ask_tool", lambda *a, **k: {})
    assert backends.rewrite_with_region("我想做手冲咖啡器具", "") == "我想做手冲咖啡器具"

def test_rewrite_with_region_echo_fallback(monkeypatch):
    # LLM 照抄原句(没写进地区)→ 事后校验机械补全, 保证句中含地区
    monkeypatch.setattr(backends, "ask_tool", lambda *a, **k: {"sentence": "我想做手冲咖啡器具"})
    out = backends.rewrite_with_region("我想做手冲咖啡器具", "美国")
    assert "美国" in out
    assert out.startswith("我想做手冲咖啡器具")

def test_rewrite_with_region_already_has_region(monkeypatch):
    # 句中已含该地区 → 直接返回, 不调用 LLM
    def _boom(*a, **k):
        raise AssertionError("不该调用 ask_tool")
    monkeypatch.setattr(backends, "ask_tool", _boom)
    assert backends.rewrite_with_region("把鞋卖到美国市场", "美国") == "把鞋卖到美国市场"
