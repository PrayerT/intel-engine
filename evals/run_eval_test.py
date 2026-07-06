import os, json
import run_eval            # 先导入: run_eval 会把仓库根加入 sys.path, 使下面的 backends 可导入
import backends

GOLDEN = os.path.join(os.path.dirname(os.path.abspath(__file__)), "golden_set.jsonl")
_QUADS = run_eval._QUADS


# ---------------- 数据完整性(直接校验 golden_set.jsonl, 无 API) ----------------
def test_golden_set_integrity():
    rows = run_eval.load_set(GOLDEN)
    ids = [r["id"] for r in rows]
    assert len(ids) == len(set(ids))                                  # id 唯一
    pos = [r for r in rows if r["label"] == "positive"]
    neg = [r for r in rows if r["label"] == "negative"]
    assert len(pos) >= 25 and len(neg) >= 15                          # 满足数量下限
    need = {"id", "title", "summary", "source_url", "published_at", "effective_at",
            "vertical", "label", "expected_gate", "rationale"}
    for r in rows:
        assert need <= set(r), "缺字段: %s" % r["id"]
        assert r["expected_gate"] in ("accept", "reject")
        assert r["expected_scope"] in ("horizontal", "vertical", "")
        assert r["expected_relevance"] in ("keep", "drop", "")
        assert r["expected_quadrant"] in _QUADS or r["expected_quadrant"] == ""
        assert r["expected_referee"] in ("kill", "")
        assert r["vertical"] in ("mexico-led", "通用外贸")
        assert r["rationale"].strip()
        # 只有相关性 keep 的条目才允许有象限(生产中只有它们走到 interpret)
        if r["expected_quadrant"]:
            assert r["expected_relevance"] != "drop", "drop 条目不应带象限: %s" % r["id"]
        # 闸门 reject 的条目不该再标 referee(闸门即毙)
        if r["expected_gate"] == "reject":
            assert r["expected_referee"] == ""
        # 真实(非合成)条目必须有可核实 URL
        if not r.get("synthetic"):
            assert r["source_url"].startswith("http"), "真实条目缺 URL: %s" % r["id"]


def test_golden_set_has_all_four_negative_families():
    rows = run_eval.load_set(GOLDEN)
    neg = [r for r in rows if r["label"] == "negative"]
    # 旧闻(referee kill 且生效日<发布日很多年) / 与品类无关(relevance drop) / 无信源合成(referee kill) / 闸门 reject
    assert any(r["expected_referee"] == "kill" and "stale" in r["id"] for r in neg)
    assert any(r["expected_relevance"] == "drop" for r in neg)
    assert any(r["expected_referee"] == "kill" and "rumor" in r["id"] for r in neg)
    assert any(r["expected_gate"] == "reject" for r in neg)


# ---------------- 指标计算(monkeypatch backends, 不打网络) ----------------
def test_prf():
    assert run_eval._prf(0, 0, 0) == (0.0, 0.0, 0.0)
    p, r, f = run_eval._prf(3, 1, 1)          # p=0.75 r=0.75 f=0.75
    assert abs(p - 0.75) < 1e-9 and abs(r - 0.75) < 1e-9 and abs(f - 0.75) < 1e-9


def test_eval_gate_metrics(monkeypatch):
    # 让 summary 承载 id, fake 闸门按 id 查预设的 is_trade 结果。
    rows = [
        {"id": "a", "title": "T", "summary": "a", "expected_gate": "accept"},   # is_trade True  -> TP
        {"id": "b", "title": "T", "summary": "b", "expected_gate": "accept"},   # is_trade False -> FN 漏报
        {"id": "c", "title": "T", "summary": "c", "expected_gate": "reject"},   # is_trade True  -> FP 误报
        {"id": "d", "title": "T", "summary": "d", "expected_gate": "reject"},   # is_trade False -> TN
        {"id": "e", "title": "T", "summary": "e"},                              # 无标注, 跳过
    ]
    truth = {"a": True, "b": False, "c": True, "d": False}
    monkeypatch.setattr(backends, "classify_trade",
                        lambda title, snippet="": {"is_trade": truth[snippet]})
    out = run_eval.eval_gate(rows)
    assert out["tp"] == 1 and out["fn"] == 1 and out["fp"] == 1 and out["tn"] == 1
    assert out["n"] == 4                                   # 无标注的 e 不计
    assert abs(out["precision"] - 0.5) < 1e-9              # 1/(1+1)
    assert abs(out["recall"] - 0.5) < 1e-9                 # 1/(1+1)
    types = {e["type"] for e in out["errors"]}
    assert "FP(误报)" in types and "FN(漏报)" in types


def test_eval_quadrant_metrics(monkeypatch):
    rows = [
        {"id": "x1", "title": "T1", "summary": "S1", "expected_quadrant": "重要紧急", "expected_relevance": "keep"},
        {"id": "x2", "title": "T2", "summary": "S2", "expected_quadrant": "重要不紧急", "expected_relevance": "keep"},
        {"id": "x3", "title": "T3", "summary": "S3", "expected_quadrant": "不重要不紧急", "expected_relevance": "keep"},
        {"id": "x4", "title": "T4", "summary": "S4", "expected_relevance": "drop"},     # 无象限, 不评
    ]
    def fake(product, items):
        m = {"x1": "重要紧急",        # 完全对
             "x2": "重要紧急",        # 错象限, 但重要性轴对(high vs high)、紧急性轴错
             # x3 故意不返回 -> missing
             }
        return [{"item_id": it["item_id"], "so_what": "", "quadrant": m[it["item_id"]]}
                for it in items if it["item_id"] in m]
    monkeypatch.setattr(backends, "interpret_items", fake)
    out = run_eval.eval_quadrant(rows, "产品")
    assert out["n"] == 3 and out["scored"] == 2 and out["missing"] == 1
    assert abs(out["exact_rate"] - 0.5) < 1e-9             # x1 对 / (x1,x2) 打分 = 1/2
    assert abs(out["importance_axis_rate"] - 1.0) < 1e-9   # x1,x2 重要性都 high
    assert abs(out["urgency_axis_rate"] - 0.5) < 1e-9      # x1 紧急对, x2 紧急错


def test_eval_referee_metrics(monkeypatch):
    # mock referee.evaluate(按 item.title 查预设 verdict), 不打网络; 校验放行存活率/毙除召回率/误判归类。
    import referee
    rows = [
        {"id": "p1", "label": "positive", "expected_relevance": "keep", "expected_referee": "",
         "title": "p1", "summary": "", "published_at": ""},                       # 应放行, 判 pass -> 存活
        {"id": "k1", "label": "negative", "expected_referee": "kill",
         "title": "k1", "summary": "", "published_at": ""},                       # 应毙, 判 kill -> 命中
        {"id": "k2", "label": "negative", "expected_referee": "kill",
         "title": "k2", "summary": "", "published_at": ""},                       # 应毙, 却判 pass -> 漏毙
        {"id": "skip", "label": "negative", "expected_gate": "reject",
         "expected_referee": "", "expected_relevance": "",
         "title": "skip", "summary": "", "published_at": ""},                     # 闸门 reject, 不进红方
    ]
    verdicts = {"p1": {"verdict": "pass"}, "k1": {"verdict": "kill"}, "k2": {"verdict": "pass"}}
    monkeypatch.setattr(referee, "evaluate", lambda product, item, **k: verdicts.get(item["title"]))
    out = run_eval.eval_referee(rows, "产品")
    assert out["n"] == 3 and out["pass_total"] == 1 and out["kill_total"] == 2   # skip 不计
    assert abs(out["pass_survival_rate"] - 1.0) < 1e-9                           # p1 存活
    assert abs(out["kill_recall"] - 0.5) < 1e-9                                  # k1 中 / k2 漏
    types = {e["type"] for e in out["errors"]}
    assert any("FALSE-PASS" in t for t in types)                                # k2 漏毙被记


def test_eval_relevance_metrics(monkeypatch):
    # 复用真实 pipeline._filter_decide + engine.cosine; 只 mock embed。
    # anchor 文本含 "LED" -> [1,0]; 含 "LED" 的条目也 [1,0](cos=1>=THETA), 否则 [0,1](cos=0<THETA)。
    def fake_embed(text):
        return [1.0, 0.0] if "led" in text.lower() else [0.0, 1.0]
    monkeypatch.setattr(backends, "embed", fake_embed)
    rows = [
        {"id": "k1", "title": "LED lamp", "summary": "", "expected_scope": "vertical", "expected_relevance": "keep"},
        {"id": "k2", "title": "generic macro tariff", "summary": "", "expected_scope": "horizontal", "expected_relevance": "keep"},  # 横向恒 keep
        {"id": "d1", "title": "steel duty", "summary": "", "expected_scope": "vertical", "expected_relevance": "drop"},
        {"id": "d2", "title": "LED but wrong-label", "summary": "", "expected_scope": "vertical", "expected_relevance": "drop"},  # 会被判 keep -> 记一个错
        {"id": "skip", "title": "x", "summary": "", "expected_scope": "", "expected_relevance": ""},                       # 跳过
    ]
    out = run_eval.eval_relevance(rows, run_eval.ANCHOR_TEXT)
    assert out["n"] == 4                                   # skip 不计
    assert abs(out["accuracy"] - 0.75) < 1e-9              # k1,k2,d1 对; d2 错
    assert out["theta"] == 0.45
    assert out["errors"] and out["errors"][0]["id"] == "d2"
