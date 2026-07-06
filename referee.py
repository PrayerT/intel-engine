#!/usr/bin/env python3
"""AI 红方审稿层: 在【分析完成】与【进入日报/提醒】之间, 对每条 (订阅×情报) 做对抗性多裁判投票去噪。

站在该订阅用户(如墨西哥 LED 卖家)立场, 默认毙稿——burden of proof 在情报上, 讲不清价值就毙:
  三个独立裁判(各一次短 LLM 调用, 互不影响), 每票 pass/kill+理由:
    ① 相关性: 跟该订阅的产品/市场【真的】相关吗(同市场不同品类=毙)。
    ② 新鲜度: 是当前有效的新动作, 还是旧闻重发/多年旧事/无信源转抄传闻(旧闻/传闻=毙)。
    ③ 可操作性: 读完有没有值得据此去做的具体经营动作(纯背景/无法行动=毙)。
  聚合: ≥2 票 kill 即毙(pass 需 ≥2 票 pass)。verdict 与三票理由落 referee_verdicts。
幂等: 已判过(pass/kill 均记)的 (sub,item) 跳过。
重试: 任一裁判未给出有效票(LLM 失败/畸形输出) -> 不落库 -> 下轮重扫命中 -> 补判(与 analysis_worker 一致)。
成本: 只跑在【已有 sub_item_analysis 行】(分析已完成)的条目上, 每条 3 次短调用; 每轮订阅数由 daemon/backfill 限流。
防锁: 写连接走 engine._harden(WAL + 30s busy_timeout), 与 ingest_daemon 并发写 subs.db 兼容。
"""
import os, sys, json, time, sqlite3, datetime
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from engine import _harden
from backends import ask_json
import analysis            # 复用 sub_item_analysis 建表语句, 保证扫描 JOIN 不因表缺失报错

BASE = os.path.dirname(os.path.abspath(__file__))
SUBS = os.path.join(BASE, "subs.db")
RADAR = os.path.join(BASE, "radar.db")

REFEREE_SCHEMA = ("CREATE TABLE IF NOT EXISTS referee_verdicts("
                  "sub_id TEXT, item_id TEXT, verdict TEXT, votes_json TEXT, ts REAL, "
                  "PRIMARY KEY(sub_id,item_id))")

JUDGES = ("relevance", "freshness", "actionability")

# 三裁判 prompt: 均为对抗性、默认毙; 只输出 {"vote":"pass|kill","reason":"..."}。
_P_RELEVANCE = (
    "你是【{product}】卖家雇佣的对抗性审稿人。立场: 默认这条情报是噪声, 除非它与你所售【{product}】的"
    "产品品类或目标市场规则【直接相关】, 否则毙掉。\n"
    "只判一件事: 这条跟【{product}】【真的相关】吗?——同一个市场但不同品类(如你卖 LED 灯具却在讲鞋类/纺织/钢铝)、"
    "泛泛而谈无落点的, 一律 kill; 确实命中你的品类, 或你作为该市场进口商必然受影响的普遍规则(关税体系/海关法/电商平台/强制认证)才 pass。\n"
    "情报: 标题《{title}》 摘要: {summary} 标签: {tags}\n"
    '只输出 JSON: {{"vote":"pass 或 kill","reason":"12字内中文理由"}}')

_P_FRESHNESS = (
    "你是【{product}】卖家雇佣的对抗性审稿人。立场: 默认毙, 除非这是【当前仍有行动价值的新动作】。\n"
    "今天是 {today}。只判: 这是【新的、当前有效】的动作/变化, 还是【旧闻重发 / 多年前旧事重提 / 无信源转抄的传闻】?\n"
    "——描述的是一年以上以前就已发生、早已尘埃落定的旧事件, 或 '[转]/传闻/或将/速看/热帖' 式的无据转抄, 判 kill; "
    "确为近期新规/新动作、或仍在生效准备窗口内的, 判 pass。\n"
    "情报: 标题《{title}》 时效/日期: {recency} 摘要: {summary}\n"
    '只输出 JSON: {{"vote":"pass 或 kill","reason":"12字内中文理由"}}')

_P_ACTIONABILITY = (
    "你是【{product}】卖家雇佣的对抗性审稿人。立场: 默认毙, 除非读完这条卖家【有值得做的具体动作】。\n"
    "只判: 作为【{product}】卖家, 读完这条有没有【值得据此去做的经营动作】(评估到岸成本/改合规/调价/换供应链或渠道/备文件…)?\n"
    "——纯背景评论/宏观感慨/无法据以行动的传闻/与经营无关的, 判 kill; 能触发一个具体经营动作的, 判 pass。\n"
    "情报: 标题《{title}》 摘要: {summary} 已生成的行动含义(so_what): {so_what} 象限: {quadrant}\n"
    '只输出 JSON: {{"vote":"pass 或 kill","reason":"12字内中文理由"}}')

_PROMPTS = {"relevance": _P_RELEVANCE, "freshness": _P_FRESHNESS, "actionability": _P_ACTIONABILITY}


def _judge(kind, product, item, so_what, quadrant):
    """单裁判一次短调用 -> {"vote":"pass|kill|","reason":...}; vote="" 表示 LLM 失败/畸形输出(无有效票)。"""
    prompt = _PROMPTS[kind].format(
        product=product or "该卖家", today=datetime.date.today().isoformat(),
        title=(item.get("title") or "")[:120], summary=(item.get("summary") or "")[:400],
        recency=(item.get("recency") or "")[:24], tags=(item.get("tags") or "")[:80],
        so_what=(so_what or "")[:200], quadrant=quadrant or "")
    d = ask_json(prompt) or {}
    vote = str(d.get("vote", "")).strip().lower()
    reason = (d.get("reason") or "").strip()[:60]
    if vote not in ("pass", "kill"):
        return {"vote": "", "reason": reason}       # 无有效票 -> 上层不落库、下轮重试
    return {"vote": vote, "reason": reason}


def evaluate(product, item, so_what="", quadrant=""):
    """三裁判独立投票 -> {"verdict":"pass|kill","votes":{judge:{vote,reason}},"kills":n} 或 None。
    任一裁判未给出有效票(疑似 LLM 中断/畸形) -> 返回 None -> 上层不落库、下轮重试(不锁定误判)。
    默认毙稿体现在裁判 prompt 立场; 聚合规则: ≥2 票 kill 即毙(pass 需 ≥2 票 pass)。"""
    votes = {k: _judge(k, product, item, so_what, quadrant) for k in JUDGES}
    if any(v["vote"] not in ("pass", "kill") for v in votes.values()):
        return None
    kills = sum(1 for v in votes.values() if v["vote"] == "kill")
    return {"verdict": "kill" if kills >= 2 else "pass", "votes": votes, "kills": kills}


def _subs_conn():
    return _harden(sqlite3.connect(SUBS, timeout=30))


def _radar_ro():
    return sqlite3.connect("file:" + RADAR + "?mode=ro", uri=True)


def _product_str(products_json, query_text):
    """订阅的产品串: products(JSON 数组) 优先, 否则回落 query_text。对齐 analysis._product_for_sub。"""
    prods = []
    if products_json:
        try:
            prods = [p for p in (json.loads(products_json) or []) if isinstance(p, str) and p]
        except Exception:
            prods = []
    return " / ".join(prods) if prods else (query_text or "")


def pending(limit=None):
    """待审 = 已有 sub_item_analysis 行(分析完成)但尚无 referee_verdicts 行的 (email 订阅, item)。
    返回 [(sub_id, product, [(item_id, so_what, quadrant)])], 按分析时间新的优先; limit 限【订阅数】(分批)。"""
    c = _subs_conn()
    try:
        c.execute(analysis.ITEM_ANALYSIS_SCHEMA)     # 表可能尚未建(分析从未跑过) -> 先建, 否则 JOIN 报错
        c.execute(REFEREE_SCHEMA)
        c.commit()
        rows = c.execute(
            "SELECT s.sub_id, s.products, s.query_text, sia.item_id, sia.so_what, sia.quadrant "
            "FROM sub_item_analysis sia "
            "JOIN subs s ON s.sub_id=sia.sub_id AND s.channel='email' "
            "LEFT JOIN referee_verdicts rv ON rv.sub_id=sia.sub_id AND rv.item_id=sia.item_id "
            "WHERE rv.item_id IS NULL "
            "ORDER BY sia.ts DESC").fetchall()
    finally:
        c.close()
    grouped, order = {}, []                          # 保序分组(rows 已按 ts DESC)
    for sub_id, products, qtext, iid, so_what, quad in rows:
        if sub_id not in grouped:
            grouped[sub_id] = {"product": _product_str(products, qtext), "items": []}
            order.append(sub_id)
        grouped[sub_id]["items"].append((iid, so_what or "", quad or ""))
    if limit is not None:
        order = order[:limit]
    return [(sid, grouped[sid]["product"], grouped[sid]["items"]) for sid in order]


def _fetch_item(rc, item_id):
    """从 radar.db 取审稿所需字段(标题/摘要/时效/信源/标签)。缺条目返回 None。"""
    row = rc.execute("SELECT title, summary, recency, source_name, tags FROM items WHERE item_id=?",
                     (item_id,)).fetchone()
    if not row:
        return None
    return {"title": row[0] or "", "summary": row[1] or "", "recency": row[2] or "",
            "source": row[3] or "", "tags": row[4] or ""}


def _save_verdict(sub_id, item_id, verdict, votes):
    c = _subs_conn()
    try:
        c.execute(REFEREE_SCHEMA)
        c.execute("INSERT OR REPLACE INTO referee_verdicts VALUES(?,?,?,?,?)",
                  (sub_id, item_id, verdict, json.dumps(votes, ensure_ascii=False), time.time()))
        c.commit()
    finally:
        c.close()


def run(limit=None):
    """对待审 (订阅×情报) 逐条过红方, 落 referee_verdicts。
    limit: 本轮最多处理的订阅数(daemon 控 LLM 突发; 存量回补分批); None=全部。
    返回统计; 单订阅异常被吞并留待下轮(不中断整批)。"""
    subs = pending(limit)
    stats = {"subs": 0, "items": 0, "pass": 0, "kill": 0}
    for sub_id, product, items in subs:
        try:
            rc = _radar_ro()
            try:
                for iid, so_what, quad in items:
                    it = _fetch_item(rc, iid)
                    if not it:
                        continue                     # radar 无此条(理论不该发生) -> 跳过
                    v = evaluate(product, it, so_what, quad)
                    if v is None:
                        continue                     # 裁判未判定 -> 不落库, 下轮重试
                    _save_verdict(sub_id, iid, v["verdict"], v["votes"])
                    stats["items"] += 1
                    stats[v["verdict"]] += 1
            finally:
                rc.close()
            stats["subs"] += 1
        except Exception as e:
            print(f"[referee] sub {sub_id} err: {e}")
    return stats


if __name__ == "__main__":
    # 也作存量回补 CLI: python3 referee.py [订阅数上限]
    lim = int(sys.argv[1]) if len(sys.argv) > 1 else None
    print("[referee]", run(lim))
