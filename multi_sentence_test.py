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

import backends

def test_analyze_demand_ring_structure(monkeypatch):
    canned = {
        "roots": ["墨西哥", "鞋子", "墨西哥"],  # 含重复,验证去重
        "groups": [
            {"root": "墨西哥",
             "rings": [["DOF公报", "海关", "海关"], ["LIGIE税率", ""]],  # 含重复/空,验证清洗
             "blindspots": ["IMMEX"]},
            {"root": "鞋子", "rings": [["鞋类"]], "blindspots": []},
            {"root": "", "rings": [["x"]], "blindspots": []},  # 空 root,验证丢弃
        ],
    }
    monkeypatch.setattr(backends, "ask_tool", lambda *a, **k: canned)
    out = backends.analyze_demand("我想做墨西哥的鞋子市场")
    assert out["roots"] == ["墨西哥", "鞋子"]
    assert len(out["groups"]) == 2
    g0 = out["groups"][0]
    assert g0["root"] == "墨西哥"
    assert g0["rings"] == [["DOF公报", "海关"], ["LIGIE税率"]]   # 去重 + 去空
    assert g0["blindspots"] == ["IMMEX"]
    assert len(out["groups"][1]["rings"]) == 1                  # 圈数可变,LLM 决定

def test_analyze_demand_empty(monkeypatch):
    monkeypatch.setattr(backends, "ask_tool", lambda *a, **k: {})
    out = backends.analyze_demand("随便")
    assert out == {"roots": [], "groups": []}

def test_save_and_find_sub_sentences(monkeypatch, tmp_path):
    monkeypatch.setattr(web, "DB", str(tmp_path / "radar.db"))
    monkeypatch.setattr(web, "SUBS_DB", str(tmp_path / "subs.db"))
    monkeypatch.setattr(web, "embed", lambda t: [0.1, 0.2, 0.3])
    sents = ["我想做墨西哥的鞋子市场", "还想看美国的关税政策"]
    web.save_sub("u@x.com", "", sents)
    row = web.find_sub("u@x.com")
    import json
    assert json.loads(row["sentences"]) == sents
    assert row["query_text"] == "\n".join(sents)   # query_text 为派生拼接

def test_parse_sentences():
    # 新前端: sentences 换行分隔
    d = {"sentences": ["墨西哥鞋子\n美国关税\n  \n墨西哥鞋子"]}
    assert web._parse_sentences(d) == ["墨西哥鞋子", "美国关税"]
    # 向后兼容: 只有旧的单 keywords
    d2 = {"keywords": ["鞋类 关税 进口"]}
    assert web._parse_sentences(d2) == ["鞋类 关税 进口"]
    # 都没有
    assert web._parse_sentences({}) == []

def test_api_requirements(monkeypatch, tmp_path):
    monkeypatch.setattr(web, "DB", str(tmp_path / "radar.db"))
    monkeypatch.setattr(web, "SUBS_DB", str(tmp_path / "subs.db"))
    monkeypatch.setattr(web, "embed", lambda t: [0.0])
    # 无订阅
    assert web.api_requirements("none@x.com") == {"exists": False, "sentences": [], "status": ""}
    # 有订阅
    web.save_sub("u@x.com", "", ["墨西哥鞋子", "美国关税"])
    out = web.api_requirements("u@x.com")
    assert out["exists"] is True
    assert out["sentences"] == ["墨西哥鞋子", "美国关税"]
    assert out["status"] == "pending"

def test_api_requirements_legacy_row(monkeypatch, tmp_path):
    # 旧行 sentences 为空 → 用 query_text 兜底成单元素列表
    monkeypatch.setattr(web, "SUBS_DB", str(tmp_path / "subs.db"))
    c = __import__("sqlite3").connect(str(tmp_path / "subs.db"))
    c.execute("CREATE TABLE subs(sub_id TEXT PRIMARY KEY, channel TEXT, user_addr TEXT, regions TEXT, keywords TEXT, query_text TEXT, emb TEXT, status TEXT, expanded TEXT, expand_note TEXT, last_crawl REAL, sentences TEXT, UNIQUE(channel,user_addr))")
    c.execute("INSERT INTO subs(sub_id,channel,user_addr,query_text,status) VALUES('x','email','old@x.com','墨西哥 鞋子','ready')")
    c.commit(); c.close()
    out = web.api_requirements("old@x.com")
    assert out["sentences"] == ["墨西哥 鞋子"]

import pipeline

def test_merge_discoveries():
    discs = [
        {"region": "墨西哥", "sources": [{"domain": "a.com", "name": "A"}],
         "candidates": [{"url": "http://a.com/1"}, {"url": "http://a.com/2"}]},
        {"region": "美国", "sources": [{"domain": "a.com", "name": "A2"}, {"domain": "b.com", "name": "B"}],
         "candidates": [{"url": "http://a.com/1"}, {"url": "http://b.com/9"}]},
        {"region": "墨西哥", "sources": [], "candidates": []},
    ]
    m = pipeline._merge_discoveries(discs)
    assert sorted(s["domain"] for s in m["sources"]) == ["a.com", "b.com"]      # domain 去重
    assert sorted(c["url"] for c in m["candidates"]) == ["http://a.com/1", "http://a.com/2", "http://b.com/9"]  # url 去重
    assert "墨西哥" in m["region"] and "美国" in m["region"]                      # region 并集

def test_topic_from_sentences():
    assert web._topic_from_sentences([]) == ""
    assert web._topic_from_sentences(["墨西哥鞋子"]) == "墨西哥鞋子"
    assert web._topic_from_sentences(["墨西哥鞋子", "美国关税", "巴西新能源"]) == "墨西哥鞋子 等3条需求"
