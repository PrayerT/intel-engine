import pipeline, sources_store


def test_stamp_credibility(monkeypatch):
    monkeypatch.setattr(sources_store, "tiers_by_domain", lambda doms: {"known.com": "authority"})
    captured = {}
    def fake_classify(items, region):
        captured["items"] = items; captured["region"] = region
        return {"new.com": {"tier": "official", "name": "NEW"}}
    monkeypatch.setattr(pipeline, "classify_sources", fake_classify)
    monkeypatch.setattr(sources_store, "upsert_sources", lambda s, r: captured.setdefault("upsert", s))
    raws = [
        {"source_url": "https://www.known.com/a", "title_zh": "T1", "tags": ["关税"]},
        {"source_url": "https://known.com/b", "title_zh": "T2", "tags": ["海关"]},
        {"source_url": "https://new.com/c", "title_zh": "T3", "tags": ["物流"]},
        {"source_url": "https://x/d", "title_zh": "T4", "tags": ["关税", "可信度:官方"]},  # 已有标签不动
    ]
    out = pipeline._stamp_credibility(raws, "墨西哥")
    cred = lambda r: [t for t in r["tags"] if t.startswith("可信度:")]
    assert cred(out[0]) == ["可信度:权威"] and cred(out[1]) == ["可信度:权威"]   # known -> authority(查表)
    assert cred(out[2]) == ["可信度:官方"]                                      # new -> official(LLM)
    assert out[3]["tags"].count("可信度:官方") == 1                             # 已有标签不重复加
    assert captured["region"] == "墨西哥"
    assert {it["domain"] for it in captured["items"]} == {"new.com"}            # 只对未知域名调 LLM
