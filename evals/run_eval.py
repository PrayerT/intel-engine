#!/usr/bin/env python3
"""黄金评测集离线评测器: 直接 import backends 的真实函数逐条评测管道, 无副作用(不写任何生产库)。
评测三段核心管道(见 backends.py / pipeline.py):
  1) 闸门  classify_trade(title, snippet)   -> is_trade  : precision/recall/F1
  2) 相关性 pipeline._filter_decide(scope, item_emb, 产品锚点) : 保留/丢弃 准确率(复用生产 THETA=0.45)
  3) 象限  interpret_items(product, items)  -> quadrant  : 精确一致率 + 重要性轴/紧急性轴一致率
(预留) capture_latency: T+24h 捕获延迟, 需接实时管道的入库时间戳, 本离线评测不计算, 仅在报告里占位。

立场/人设: 出口墨西哥的 LED 照明灯具卖家(兼营美线); expected_quadrant/expected_relevance 均按此立场标注。

用法:
  python3 run_eval.py                     # 全部子集
  python3 run_eval.py --subset gate       # 只跑闸门
  python3 run_eval.py --subset quadrant   # 只跑象限
  python3 run_eval.py --subset relevance  # 只跑相关性(产品锚点 cosine)
  python3 run_eval.py --set golden_set.jsonl --product "墨西哥 LED照明灯具" --json out.json
无本地 API key 时结果无意义(见 README): 请在有 key 的环境(如 VPS, 只读)运行。
"""
import os, sys, json, argparse

BASE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(BASE)
if REPO not in sys.path:
    sys.path.insert(0, REPO)                 # 让 `import backends` 生效(evals/ 上一层是仓库根)

import backends                               # 闸门/象限/向量 均来自此(见 backends.py)

DEFAULT_SET = os.path.join(BASE, "golden_set.jsonl")
PRODUCT_DEFAULT = "墨西哥 LED照明灯具"        # 传给 interpret_items 的产品串(评测立场)
ANCHOR_TEXT = "LED 照明灯具 LED lamp lighting fixture luminaria iluminacion"  # 相关性产品锚点文本

# 象限 -> (重要性, 紧急性) 轴。来源: pipeline.py:52 _QUADRANT 的反向映射, 用于算"单轴一致率"。
_Q_AXES = {"重要紧急": ("high", "high"), "重要不紧急": ("high", "low"),
           "不重要紧急": ("low", "high"), "不重要不紧急": ("low", "low")}
_QUADS = set(_Q_AXES)


def load_set(path):
    rows = []
    with open(path, encoding="utf-8") as f:
        for ln in f:
            ln = ln.strip()
            if ln:
                rows.append(json.loads(ln))
    return rows


def _prf(tp, fp, fn):
    p = tp / (tp + fp) if (tp + fp) else 0.0
    r = tp / (tp + fn) if (tp + fn) else 0.0
    f = 2 * p * r / (p + r) if (p + r) else 0.0
    return p, r, f


# ---------------- 子集 1: 闸门 ----------------
def eval_gate(rows):
    """classify_trade 的 is_trade vs expected_gate。正类=应通过(accept)。
    只评有明确 expected_gate 的条目。返回指标与逐条错误(FP/FN)。"""
    tp = fp = fn = tn = 0
    errors = []
    for r in rows:
        exp = r.get("expected_gate")
        if exp not in ("accept", "reject"):
            continue
        out = backends.classify_trade(r.get("title", ""), r.get("summary", "")) or {}
        pred = bool(out.get("is_trade"))
        want = (exp == "accept")
        if want and pred:
            tp += 1
        elif want and not pred:
            fn += 1; errors.append({"id": r["id"], "type": "FN(漏报)", "title": r.get("title", "")[:60]})
        elif (not want) and pred:
            fp += 1; errors.append({"id": r["id"], "type": "FP(误报)", "title": r.get("title", "")[:60]})
        else:
            tn += 1
    p, rc, f = _prf(tp, fp, fn)
    return {"subset": "gate", "n": tp + fp + fn + tn,
            "tp": tp, "fp": fp, "fn": fn, "tn": tn,
            "precision": round(p, 4), "recall": round(rc, 4), "f1": round(f, 4),
            "errors": errors}


# ---------------- 子集 2: 象限 ----------------
def eval_quadrant(rows, product):
    """interpret_items 的 quadrant vs expected_quadrant。只评有合法 expected_quadrant 的条目
    (即相关性 keep 的正样本 —— 生产中只有它们会走到 interpret)。批量喂一次, 省调用。"""
    subj = [r for r in rows if r.get("expected_quadrant") in _QUADS]
    items = [{"item_id": r["id"], "title": r.get("title", ""), "summary": r.get("summary", "")} for r in subj]
    outs = backends.interpret_items(product, items) if items else []
    by = {o["item_id"]: o for o in outs}
    exact = imp_ok = urg_ok = scored = missing = 0
    errors = []
    for r in subj:
        pred = by.get(r["id"])
        eq = r["expected_quadrant"]
        if not pred:
            missing += 1
            errors.append({"id": r["id"], "type": "MISSING(未返回解读)", "expected": eq})
            continue
        pq = pred.get("quadrant", "")
        scored += 1
        if pq == eq:
            exact += 1
        else:
            errors.append({"id": r["id"], "type": "MISMATCH", "expected": eq, "got": pq or "(空/非法)"})
        if pq in _Q_AXES:                       # 单轴一致率(非法/空象限不计入轴命中)
            if _Q_AXES[pq][0] == _Q_AXES[eq][0]:
                imp_ok += 1
            if _Q_AXES[pq][1] == _Q_AXES[eq][1]:
                urg_ok += 1
    n = len(subj)
    denom = scored or 1
    return {"subset": "quadrant", "n": n, "scored": scored, "missing": missing,
            "exact_rate": round(exact / denom, 4),
            "importance_axis_rate": round(imp_ok / denom, 4),
            "urgency_axis_rate": round(urg_ok / denom, 4),
            "errors": errors}


# ---------------- 子集 3: 相关性(产品锚点 cosine) ----------------
def eval_relevance(rows, anchor_text):
    """复用生产的产品相关性闸 pipeline._filter_decide(scope, item_emb, [anchor])(THETA=0.45)。
    用条目自带的 expected_scope 隔离出'纯相关性'这一段(不依赖 classify 的 scope 判定)。
    只评有 expected_relevance(keep/drop) 且 expected_scope(horizontal/vertical) 的条目。"""
    from engine import cosine                  # 纯函数, 见 engine.py:69
    from pipeline import THETA, _filter_decide  # 见 pipeline.py:59/61
    subj = [r for r in rows
            if r.get("expected_relevance") in ("keep", "drop")
            and r.get("expected_scope") in ("horizontal", "vertical")]
    anchor = backends.embed(anchor_text)
    correct = 0
    errors = []
    cos_keep, cos_drop = [], []
    for r in subj:
        emb = backends.embed((r.get("title", "") + " " + r.get("summary", ""))[:1500])
        scope = r["expected_scope"]
        kept = _filter_decide(scope, emb, [anchor])
        pred = "keep" if kept else "drop"
        exp = r["expected_relevance"]
        c = cosine(anchor, emb)
        (cos_keep if exp == "keep" else cos_drop).append(round(c, 3))
        if pred == exp:
            correct += 1
        else:
            errors.append({"id": r["id"], "type": "REL-MISMATCH", "expected": exp,
                           "got": pred, "scope": scope, "cosine": round(c, 3)})
    n = len(subj)
    return {"subset": "relevance", "n": n, "theta": THETA,
            "accuracy": round(correct / (n or 1), 4),
            "cosine_keep_sorted": sorted(cos_keep), "cosine_drop_sorted": sorted(cos_drop),
            "errors": errors}


# ---------------- 子集 4: 红方审稿(多裁判投票去噪) ----------------
def eval_referee(rows, product):
    """referee.evaluate 的 verdict vs 期望。验收口径(对抗性去噪的两类底线):
      - 应放行(pass): 正样本且相关性 keep、未标 kill(label=positive & relevance=keep & referee!=kill) —— 好稿【不得被误毙】。
      - 应毙除(kill): 标了 referee=kill 的噪声(旧闻重发/无信源传闻/越品类) —— 噪声【必须被毙】。
      其余(闸门 reject / 上游相关性已 drop 且未标 kill)不进红方, 跳过。
    指标: 放行存活率(好稿保留)、毙除召回率(噪声拦截), 并列出误毙 FALSE-KILL / 漏毙 FALSE-PASS。
    每条 = 3 次裁判短调用; 无 key 时 evaluate 内部 ask_json 返回 {} -> 全裁判无有效票 -> verdict=None(结果无意义)。"""
    import referee
    subj = []                                         # [(row, expect_verdict)]
    for r in rows:
        if r.get("expected_referee") == "kill":
            subj.append((r, "kill"))
        elif r.get("label") == "positive" and r.get("expected_relevance") == "keep":
            subj.append((r, "pass"))
    pass_tot = sum(1 for _, e in subj if e == "pass")
    kill_tot = sum(1 for _, e in subj if e == "kill")
    pass_ok = kill_ok = undecided = 0
    errors = []
    for r, exp in subj:
        item = {"title": r.get("title", ""), "summary": r.get("summary", ""),
                "recency": r.get("published_at", ""), "source": "", "tags": ""}
        v = referee.evaluate(product, item)           # 无 so_what/象限也可判(仅少一路信号)
        got = v["verdict"] if v else None
        if got is None:
            undecided += 1
            errors.append({"id": r["id"], "type": "UNDECIDED(裁判未判定)", "expected": exp})
            continue
        if exp == "pass" and got == "pass":
            pass_ok += 1
        elif exp == "kill" and got == "kill":
            kill_ok += 1
        elif exp == "pass" and got == "kill":
            errors.append({"id": r["id"], "type": "FALSE-KILL(误毙好稿)", "expected": exp, "got": got,
                           "votes": (v or {}).get("votes", {})})
        elif exp == "kill" and got == "pass":
            errors.append({"id": r["id"], "type": "FALSE-PASS(漏毙噪声)", "expected": exp, "got": got,
                           "votes": (v or {}).get("votes", {})})
    return {"subset": "referee", "n": len(subj), "pass_total": pass_tot, "kill_total": kill_tot,
            "undecided": undecided,
            "pass_survival_rate": round(pass_ok / (pass_tot or 1), 4),
            "kill_recall": round(kill_ok / (kill_tot or 1), 4),
            "errors": errors}


def _backend_notice():
    if backends.SUM_BACKEND != "deepseek" and not backends.DEEPSEEK_KEY:
        print("!! 注意: 未检测到 DeepSeek key, 闸门/象限将回落 Ollama; 若本机无 Ollama, 结果无意义(见 README)。",
              file=sys.stderr)


def main(argv=None):
    ap = argparse.ArgumentParser(description="黄金评测集离线评测器(无副作用)")
    ap.add_argument("--set", dest="path", default=DEFAULT_SET, help="golden_set.jsonl 路径")
    ap.add_argument("--subset", choices=["gate", "quadrant", "relevance", "referee", "all"], default="all")
    ap.add_argument("--product", default=PRODUCT_DEFAULT, help="传给 interpret_items 的产品串")
    ap.add_argument("--json", dest="json_out", default="", help="把结果写为 JSON 文件")
    args = ap.parse_args(argv)

    _backend_notice()
    rows = load_set(args.path)
    print("载入 %d 条 (backend: SUM=%s EMBED=%s)\n" % (len(rows), backends.SUM_BACKEND, backends.EMBED_BACKEND))

    results = {}
    if args.subset in ("gate", "all"):
        results["gate"] = eval_gate(rows)
    if args.subset in ("quadrant", "all"):
        results["quadrant"] = eval_quadrant(rows, args.product)
    if args.subset in ("relevance", "all"):
        results["relevance"] = eval_relevance(rows, ANCHOR_TEXT)
    if args.subset in ("referee", "all"):
        results["referee"] = eval_referee(rows, args.product)
    results["capture_latency"] = {"note": "预留: T+24h 捕获延迟需接实时管道入库时间戳, 离线评测不计算。"}

    _print_report(results)
    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as f:
            json.dump(results, f, ensure_ascii=False, indent=2)
        print("\n结果已写入 %s" % args.json_out)
    return results


def _print_report(results):
    g = results.get("gate")
    if g:
        print("== 闸门 gate (classify_trade.is_trade) ==")
        print("  n=%d  TP=%d FP=%d FN=%d TN=%d" % (g["n"], g["tp"], g["fp"], g["fn"], g["tn"]))
        print("  precision=%.3f  recall=%.3f  f1=%.3f" % (g["precision"], g["recall"], g["f1"]))
        for e in g["errors"]:
            print("    [%s] %s  %s" % (e["type"], e["id"], e.get("title", "")))
        print()
    q = results.get("quadrant")
    if q:
        print("== 象限 quadrant (interpret_items.quadrant) ==")
        print("  n=%d scored=%d missing=%d" % (q["n"], q["scored"], q["missing"]))
        print("  exact=%.3f  重要性轴=%.3f  紧急性轴=%.3f"
              % (q["exact_rate"], q["importance_axis_rate"], q["urgency_axis_rate"]))
        for e in q["errors"]:
            print("    [%s] %s  期望=%s 实得=%s" % (e["type"], e["id"], e.get("expected", ""), e.get("got", "")))
        print()
    r = results.get("relevance")
    if r:
        print("== 相关性 relevance (产品锚点 cosine, THETA=%.2f) ==" % r["theta"])
        print("  n=%d  accuracy=%.3f" % (r["n"], r["accuracy"]))
        print("  cosine keep=%s" % r["cosine_keep_sorted"])
        print("  cosine drop=%s" % r["cosine_drop_sorted"])
        for e in r["errors"]:
            print("    [%s] %s  期望=%s 实得=%s scope=%s cos=%.3f"
                  % (e["type"], e["id"], e["expected"], e["got"], e["scope"], e["cosine"]))
        print()
    ref = results.get("referee")
    if ref:
        print("== 红方审稿 referee (多裁判投票 verdict) ==")
        print("  n=%d  应放行=%d 应毙=%d  未判定=%d"
              % (ref["n"], ref["pass_total"], ref["kill_total"], ref["undecided"]))
        print("  放行存活率=%.3f  毙除召回率=%.3f" % (ref["pass_survival_rate"], ref["kill_recall"]))
        for e in ref["errors"]:
            print("    [%s] %s  期望=%s 实得=%s" % (e["type"], e["id"], e.get("expected", ""), e.get("got", "")))
        print()
    print("== capture_latency ==\n  %s" % results["capture_latency"]["note"])


if __name__ == "__main__":
    main()
