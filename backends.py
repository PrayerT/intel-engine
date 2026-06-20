#!/usr/bin/env python3
"""LLM 后端抽象: embed + summarize, 按环境切换【本地 Ollama】或【云 API: DeepSeek 摘要 + SiliconFlow 向量】。
- 本地开发: 有 key 默认走 API; 无 key 回落 Ollama。
- VPS 部署: 同样走 API -> VPS 只需跑最小 poller, 不装本地模型(2核2G 足够)。
keys 从环境变量读; 自动加载同目录 ./.env 或 ~/yiju/.env(部署时把 .env 放到 poller 同目录)。
合规: 摘要 prompt 强约束"用自己的话、禁止复制正文"。
"""
import os, json, urllib.request, urllib.error, time

def _load_env():
    for p in [os.path.join(os.path.dirname(__file__), ".env"), os.path.expanduser("~/yiju/.env")]:
        if os.path.exists(p):
            for line in open(p):
                line = line.strip()
                if "=" in line and not line.startswith("#"):
                    k, v = line.split("=", 1)
                    os.environ.setdefault(k, v.strip().strip('"').strip("'"))
_load_env()

DEEPSEEK_KEY = os.getenv("DEEPSEEK_API_KEY", "")
SF_KEY = os.getenv("SILICONFLOW_API_KEY", "")
SF_BASE = os.getenv("SILICONFLOW_BASE_URL", "https://api.siliconflow.cn/v1").rstrip("/")
OLLAMA = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434")

EMBED_BACKEND = os.getenv("EMBED_BACKEND", "siliconflow" if SF_KEY else "ollama")
SUM_BACKEND = os.getenv("SUMMARIZE_BACKEND", "deepseek" if DEEPSEEK_KEY else "ollama")

def _post(url, payload, key=None, timeout=90):
    h = {"Content-Type": "application/json"}
    if key:
        h["Authorization"] = f"Bearer {key}"
    req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers=h)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "ignore")[:400]
        raise RuntimeError(f"HTTP {e.code} {url.split('//')[-1].split('/')[0]}: {body}") from None

def _post_stream(url, payload, key=None, timeout=120):
    """流式 POST(OpenAI/DeepSeek 兼容 SSE):逐个 yield content 增量 token。"""
    h = {"Content-Type": "application/json"}
    if key:
        h["Authorization"] = f"Bearer {key}"
    req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers=h)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        for raw in r:                       # 按 \n 行迭代(HTTP chunked 增量到达)
            line = raw.decode("utf-8", "ignore").strip()
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            try:
                obj = json.loads(data)
                tok = (obj["choices"][0].get("delta", {}) or {}).get("content") or ""
            except Exception:
                tok = ""
            if tok:
                yield tok

# ===== 流式分析:LLM 逐行输出关键词网络,边生成边按行 yield(SSE 端点用) =====
# 结构(根数/圈数/每圈词数)完全交给 LLM 自定;仅用 max_tokens 做 token 预算安全阀防跑飞,不数节点。
_STREAM_MAX_TOKENS = 1100
_ANALYZE_STREAM = ("你在帮中国跨境卖家做出海/外贸情报。需求: {q}\n已确定目标市场(地区): {region}\n"
    "请【逐行】输出一张关键词情报网络,每行一个节点,严格用下面管道符格式,不要任何额外文字/解释/markdown/代码块:\n"
    "ROOT|product|<产品品类根词>\n"
    "ROOT|region|<目标市场>|<该地区ISO3166两字母码小写,如us/mx/de>\n"
    "WORD|<所属根词>|<圈号,1是最内圈>|<关键词,2-8字>|<是否盲点,0或1>\n"
    "⚠️WORD 第 2 段=该词所属的【根词原文】,必须与上面某条 ROOT 输出的词【完全一致】(如「手工皮具」「{region}」),"
    "【绝不】填 product/region 这种类别名。例:ROOT|product|手工皮具 之后写 WORD|手工皮具|1|植鞣革|0;"
    "ROOT|region|{region}|us 之后写 WORD|{region}|1|进口关税|0。\n"
    "输出顺序=生长顺序:先输出全部 ROOT 行(若干产品根 + 恰一个地区根=目标市场「{region}」),"
    "再由内到外逐圈输出 WORD 行。\n"
    "【精炼】:根数、圈数、每圈词数你按信息价值自定,只放最关键的——宁可少而准,不凑数、不发散。\n"
    "- product 根的 WORD:只放品类细化/配件/规格/材质/用途,【严禁】国家/认证/关税/海关/平台/物流/支付等市场词。\n"
    "- region 根的 WORD:只放该市场入市要素——进口关税/HS、海关清关、强制认证(美FDA/FCC、墨NOM、欧CE…)、电商平台与规则、物流、支付、合规红线。\n"
    "- 盲点=用户大概率没想到但高相关的词,该 WORD 末位标 1(其余标 0),每根标几个盲点即可。\n"
    "每词具体、去重、能在真实新闻/官方渠道检索到。")

def analyze_stream_lines(sentence, region):
    """生成器:逐行 yield LLM 流式输出的完整行(供 /api/analyze/stream)。行协议见 _ANALYZE_STREAM。
    结构由 LLM 自定;仅靠 max_tokens 预算防跑飞(不在后端数节点/塑形)。前端按行解析+去重。"""
    if SUM_BACKEND != "deepseek":
        return
    payload = {"model": os.getenv("DEEPSEEK_MODEL", "deepseek-chat"),
               "messages": [{"role": "user", "content": _ANALYZE_STREAM.format(q=(sentence or "")[:200], region=(region or "").strip() or "未指定")}],
               "stream": True, "temperature": 0.3, "max_tokens": _STREAM_MAX_TOKENS}
    buf = ""
    for tok in _post_stream("https://api.deepseek.com/v1/chat/completions", payload, DEEPSEEK_KEY, 120):
        buf += tok
        while "\n" in buf:
            ln, buf = buf.split("\n", 1)
            ln = ln.strip()
            if ln:
                yield ln
    if buf.strip():
        yield buf.strip()

def embed(text):
    text = (text or "")[:1500]
    if EMBED_BACKEND == "siliconflow":
        r = _post(SF_BASE + "/embeddings", {"model": "BAAI/bge-m3", "input": text}, SF_KEY, 60)
        return r["data"][0]["embedding"]
    r = _post(OLLAMA + "/api/embeddings", {"model": "bge-m3", "prompt": text}, None, 60)
    return r["embedding"]

_PROMPT = ("你是中立、客观的新闻情报分析师。请忠实、客观地概括下面这条内容【本身】—— 无论它属于政治/经济/社会民生/科技/产业/贸易/"
    "体育文娱等任何主题, 都按其真实主题如实概括, 不带任何预设立场或角度, 不为任何特定用途或人群改写。"
    "禁止逐句翻译或复制原文; 信息不足就留空或写「原文未明确」, 严禁编造未出现的数字/日期/机构名。只输出 JSON: "
    '{{"title_zh":"原创中文标题<30字, 忠实反映主题、不夸大", '
    '"summary_zh":"120-220字客观要点(自己组织语言, 不照抄原句)", '
    '"category":"主题分类, 从[关税/海关/税务/平台规则/物流/选品/支付/宏观经济/产业/政治/社会民生/科技/体育文娱/其他]选最贴切的一个", '
    '"tags":["3-5个忠实主题标签"], '
    '"needs_official_verify":"政策/法规/税率/统计数据类填 true 的布尔值"}}\n'
    "【来源】{source} | {url} | 时效:{recency}\n【原文内容】\n{body}")

def summarize(body, source="", url="", recency="", model=None):
    prompt = _PROMPT.format(source=source, url=url, recency=recency, body=(body or "")[:5000])
    t0 = time.time()
    if SUM_BACKEND == "deepseek":
        ds_model = model if (model or "").startswith("deepseek") else os.getenv("DEEPSEEK_MODEL", "deepseek-chat")
        r = _post("https://api.deepseek.com/v1/chat/completions",
                  {"model": ds_model, "messages": [{"role": "user", "content": prompt}],
                   "response_format": {"type": "json_object"}, "temperature": 0.3}, DEEPSEEK_KEY, 90)
        raw = r["choices"][0]["message"]["content"]
    else:
        r = _post(OLLAMA + "/api/generate",
                  {"model": model or "qwen3.5:9b", "prompt": "/no_think " + prompt, "stream": False,
                   "think": False, "format": "json", "options": {"temperature": 0.3}}, None, 180)
        raw = r.get("response", "")
    try:
        item = json.loads(raw)
    except Exception:
        item = {"_raw": raw[:300], "_parse_error": True}
    item["_backend"] = SUM_BACKEND
    item["_seconds"] = round(time.time() - t0, 1)
    return item


def ask_json(prompt, temperature=0.4):
    """通用 JSON 问答(给搜索意图分析/推荐词用)。返回 dict, 失败返回 {}。"""
    try:
        if SUM_BACKEND == "deepseek":
            r = _post("https://api.deepseek.com/v1/chat/completions",
                      {"model": os.getenv("DEEPSEEK_MODEL", "deepseek-chat"),
                       "messages": [{"role": "user", "content": prompt}],
                       "response_format": {"type": "json_object"}, "temperature": temperature}, DEEPSEEK_KEY, 60)
            raw = r["choices"][0]["message"]["content"]
        else:
            r = _post(OLLAMA + "/api/generate",
                      {"model": os.getenv("OLLAMA_MODEL", "qwen3.5:9b"), "prompt": "/no_think " + prompt,
                       "stream": False, "think": False, "format": "json", "options": {"temperature": temperature}}, None, 120)
            raw = r.get("response", "")
        return json.loads(raw)
    except Exception:
        return {}


def ask_tool(prompt, name, description, parameters, temperature=0.3):
    """用 function calling 强制结构化输出: deepseek 走 tools + tool_choice 强制调用该函数,
    返回的 arguments 严格符合 parameters(JSON Schema); ollama 回退到 ask_json。
    返回解析后的 dict, 失败返回 {}。"""
    try:
        if SUM_BACKEND == "deepseek":
            r = _post("https://api.deepseek.com/v1/chat/completions",
                      {"model": os.getenv("DEEPSEEK_MODEL", "deepseek-chat"),
                       "messages": [{"role": "user", "content": prompt}],
                       "tools": [{"type": "function", "function": {
                           "name": name, "description": description, "parameters": parameters}}],
                       "tool_choice": {"type": "function", "function": {"name": name}},
                       "temperature": temperature}, DEEPSEEK_KEY, 60)
            tc = r["choices"][0]["message"]["tool_calls"][0]
            return json.loads(tc["function"]["arguments"])
        return ask_json(prompt + "\n请只输出符合上述要求的 JSON。", temperature)
    except Exception:
        return {}


_CLASSIFY = ("你是跨境外贸情报分类器。下面是墨西哥/拉美的一条新闻或官方公告(标题, 可能附正文开头)。\n"
    "判断它是否与【跨境外贸生态】相关 —— 包括: 关税/海关/税务/贸易法规/反倾销/原产地/进出口管制/IMMEX; "
    "各品类的进口规定与认证(如 NOM 标准); 物流/港口/清关; 支付与金融(OXXO/SPEI/fintech); "
    "电商平台规则(Mercado Libre/Amazon/TikTok Shop/Shein 等); 以及影响进口成本的汇率/宏观经济。\n"
    "与上述无关的纯政治选举/体育/娱乐/犯罪社会/地方民生等, 判为不相关。判断【从宽】: 只要可能影响跨境卖家就算相关。\n"
    "再按【对中国跨境卖家的行动价值】打两个维度(只在相关时有意义):\n"
    "- importance 重要性: 是否实质影响卖家的成本/准入/合规/销路 —— 关税认证准入、平台规则、强制标准变动=high; 泛行业评论/历史回顾/边缘话题=low。\n"
    "- urgency 紧急性: 是否有时间窗或需尽快行动 —— 新规即将生效/已生效/突发事件=high; 长期趋势/背景分析/无明确时点=low。\n"
    "- scope 影响面: horizontal=影响【所有进口商、不分品类】的普遍变动(普遍关税体系/海关法规/进口通则/电商平台规则/支付/汇率宏观); vertical=只针对【特定品类/产品】(某品类反倾销、某产品专门 NOM、某行业特定措施)。\n"
    '只输出 JSON: {{"is_trade": true或false, "title_zh":"忠实中文标题<30字", '
    '"category":"从[关税/海关/税务/平台规则/物流/选品/支付/宏观经济/产业/其他]里选最贴切的一个", '
    '"importance":"high或low", "urgency":"high或low", "scope":"horizontal或vertical"}}\n'
    "【标题】{title}\n【正文开头】{snippet}")

def classify_trade(title, snippet=""):
    """Tier1 廉价闸门: 仅凭标题(+少量正文开头)判断外贸相关性, 顺带产出中文标题与分类。
    不喂全文 -> 单条成本极低; 语义判断而非关键词匹配 -> 不会漏掉没预设过的细分品类。"""
    prompt = _CLASSIFY.format(title=(title or "")[:200], snippet=(snippet or "")[:300])
    d = ask_json(prompt) or {}
    imp = "high" if str(d.get("importance", "")).strip().lower() == "high" else "low"
    urg = "high" if str(d.get("urgency", "")).strip().lower() == "high" else "low"
    scope = "horizontal" if str(d.get("scope", "")).strip().lower() == "horizontal" else "vertical"
    return {"is_trade": bool(d.get("is_trade")), "title_zh": d.get("title_zh") or "",
            "category": d.get("category") or "", "importance": imp, "urgency": urg, "scope": scope}


_EXPAND = ("你在帮一个中国跨境卖家做墨西哥外贸情报。卖家给的种子词(可能是中文品类/业务词): {seed}\n"
    "把它脑暴成一整套【西班牙语】检索关键词, 覆盖该业务的全链路环节: "
    "选品/市场、进口与关税、海关清关、合规与认证(如 NOM)、反倾销/原产地、HS 税则、物流仓储、支付与金融、电商平台规则。\n"
    "每个词要能直接在墨西哥新闻或官方公报里检索到相关内容; 用西语; 8-16 个; 具体(可含品类名)、去重、不要太宽泛的单字。\n"
    '只输出 JSON: {{"queries":["西语检索词1","西语检索词2", ...], "summary_zh":"一句话说明这套词覆盖了哪些环节"}}')

def expand_keywords(seed):
    """把用户的种子词脑暴成覆盖全链路的西语检索词集(供定向爬取用)。返回 (queries, summary_zh)。"""
    d = ask_json(_EXPAND.format(seed=seed)) or {}
    qs = [q.strip() for q in (d.get("queries") or []) if isinstance(q, str) and q.strip()][:16]
    return qs, d.get("summary_zh", "")


# ========== 关键词分析页: 外贸需求 -> 中文关键词情报网络(自定圈数, function calling) ==========
_ANALYZE = ("你在帮中国跨境卖家做出海/外贸情报。用户想做的生意: {sentence}\n"
    "已确定目标市场(地区): {region}\n"
    "把它解析成一张关键词情报网络, 全部用【中文】(平台名/税则号/认证缩写可保留原文)。\n"
    "roots 分两类, 每个 root 一个 group, group 必须标 kind:\n"
    "- kind='product' 产品根: 从需求提取的品类/产品(去掉'我/想/做/的'等虚词)。其 rings 由内到外【只讲产品本身】"
    "——品类细化/配件/规格/材质/用途/关联品类。【严禁】出现任何国家、认证、关税、海关、平台、物流、支付等市场词。\n"
    "- kind='region' 地区根: 若已给定具体目标市场「{region}」, 则 root 必须就是它, 有且仅有一个; "
    "若目标市场为'未指定'(正常流程不会发生), 则【只输出 product 根、不要 region 根、不要编造任何地区】。其 rings 由内到外讲【该市场入市要素】"
    "——进口关税/HS税则、海关清关、强制认证体系(墨西哥=NOM/IMMEX/DOF,美国=FDA/FCC,欧盟=CE/CBAM,中东=SASO/Halal)、"
    "主流电商平台与规则、物流仓储、支付、合规红线。并给 country_codes(该地区 ISO3166 两字母码,小写)。\n"
    "每个 root 圈数你按信息纵深【自行决定】(简单1-2圈,复杂3+圈);每词 2-8 字、具体、去重、能在真实新闻/官方渠道检索到。\n"
    "blindspots: 各 group 的 rings 里属于'用户大概率没想到但高相关'的盲点词子集。\n"
    "【关键】认证/关税/平台等市场词只能出现在 region 根, 绝不掺进 product 根; 也绝不引入句子或目标市场未涉及的国家或地区。\n"
    "通过 build_keyword_network 函数返回结构化结果。")

_ANALYZE_SCHEMA = {
    "type": "object",
    "properties": {
        "roots": {
            "type": "array", "items": {"type": "string"},
            "description": "从需求提取的有效中文主题词(已去口语虚词)",
        },
        "groups": {
            "type": "array",
            "description": "每个 root 一组, 由内到外分若干圈",
            "items": {
                "type": "object",
                "properties": {
                    "root": {"type": "string", "description": "主题词, 须出现在 roots 中"},
                    "kind": {"type": "string", "enum": ["product", "region"],
                             "description": "product=产品根(只品类词) / region=地区根(只市场词)"},
                    "country_codes": {"type": "array", "items": {"type": "string"},
                                      "description": "region 根: 该地区 ISO3166 两字母码(小写); product 根留空"},
                    "rings": {
                        "type": "array",
                        "description": "由内到外的若干圈, 圈数自行决定(简单1-2圈,复杂3+圈); 每圈是该层关键词数组",
                        "items": {"type": "array", "items": {"type": "string"}},
                    },
                    "blindspots": {
                        "type": "array", "items": {"type": "string"},
                        "description": "rings 中出现过的词里属于'没想到但高相关'的盲点词子集",
                    },
                },
                "required": ["root", "kind", "rings", "blindspots"],
            },
        },
    },
    "required": ["roots", "groups"],
}

def _clean_words(arr, n):
    out, seen = [], set()
    for x in (arr or []):
        if isinstance(x, str):
            x = x.strip()
            if x and x not in seen:
                seen.add(x); out.append(x)
    return out[:n]

def _clean_codes(arr, n=20):
    # ISO3166 两字母码:小写、去重、截断 n 个
    out, seen = [], set()
    for c in (arr or []):
        if isinstance(c, str) and len(c.strip()) == 2:
            cc = c.strip().lower()
            if cc not in seen:
                seen.add(cc); out.append(cc)
    return out[:n]

def analyze_demand(sentence, region=""):
    """把外贸需求解析成关键词情报网络: roots 分 product/region 两类根,
    认证/关税/平台只挂 region 根; region 由调用方(地区解析阶梯)给定。
    返回 {"roots":[...], "groups":[{"root","kind","rings","blindspots"[,"country_codes"]}]}。
    偶发空返回时降温重试一次。"""
    prompt = _ANALYZE.format(sentence=(sentence or "")[:200], region=(region or "").strip() or "未指定")
    roots, groups = [], []
    for temp in (0.3, 0.0):
        d = ask_tool(prompt, "build_keyword_network",
                     "构建外贸需求的关键词情报网络(产品根/地区根分离)", _ANALYZE_SCHEMA, temperature=temp) or {}
        roots = _clean_words(d.get("roots"), 8)
        groups = []
        for g in (d.get("groups") or []):
            if not isinstance(g, dict):
                continue
            root = (g.get("root") or "").strip()
            if not root:
                continue
            rings = []
            for r in (g.get("rings") or []):
                cw = _clean_words(r, 6)
                if cw:
                    rings.append(cw)
            kind = "region" if g.get("kind") == "region" else "product"
            blindspots = _clean_words(g.get("blindspots"), 8)
            grp = {"root": root, "kind": kind, "rings": rings, "blindspots": blindspots}
            if kind == "region":
                grp["country_codes"] = _clean_codes(g.get("country_codes"))
            groups.append(grp)
        if groups:
            break
    return {"roots": roots, "groups": groups}


_RESOLVE = ("用户在做跨境外贸, 给的需求句: {sentence}\n"
    "该用户其他需求已涉及的目标市场: {markets}\n"
    "判断这条需求【是否已明确目标国家/地区】(可能一个,也可能多个):\n"
    "- 句子里已点明地区(如'卖到美国/做墨西哥市场/卖到意大利和美国') → has_region=true, "
    "regions=句中明确出现的【全部】目标地区(中文数组,一个或多个)。\n"
    "- 没点明 → has_region=false, 给 2-4 个该品类最可能的候选目标市场(中文, suggestions)。\n"
    "regions/suggestions 用中文国家或地区名; country_codes 给 regions 的 ISO3166 两字母码(小写)。\n"
    "通过 resolve_region 函数返回。")

_RESOLVE_SCHEMA = {
    "type": "object",
    "properties": {
        "has_region": {"type": "boolean", "description": "句中是否已明确目标地区"},
        "regions": {"type": "array", "items": {"type": "string"},
                    "description": "已明确时句中出现的全部目标地区(中文,可多个);否则留空"},
        "suggestions": {"type": "array", "items": {"type": "string"},
                        "description": "未明确时该品类的候选目标市场(中文)"},
        "country_codes": {"type": "array", "items": {"type": "string"},
                          "description": "regions 的 ISO3166 两字母码(小写)"},
    },
    "required": ["has_region"],
}

def resolve_region(sentence, known_markets=None):
    """判断需求句目标地区: explicit(已明确,可多个 regions)或 needs_completion(缺失,给候选)。
    已知市场置顶进候选;不自动套用。"""
    mk = [m.strip() for m in (known_markets or []) if isinstance(m, str) and m.strip()]
    prompt = _RESOLVE.format(sentence=(sentence or "")[:200], markets=("、".join(mk) or "无"))
    d = ask_tool(prompt, "resolve_region", "判断需求句目标地区或给候选", _RESOLVE_SCHEMA) or {}
    regions = _clean_words(d.get("regions"), 6)
    if d.get("has_region") and regions:
        return {"regions": regions, "region": regions[0], "source": "explicit",
                "suggestions": [], "country_codes": _clean_codes(d.get("country_codes"))}
    suggestions = _clean_words(mk + _clean_words(d.get("suggestions"), 6), 6)
    return {"regions": [], "region": "", "source": "needs_completion",
            "suggestions": suggestions, "country_codes": []}


_REWRITE = ("用户的跨境外贸需求原句: {sentence}\n"
    "已确定目标市场:【{region}】。请把原句改写成一句自然、完整的中文需求, "
    "句中【必须明确出现目标市场「{region}」】(例:'我想做手冲咖啡器具' + 美国 → '我想把手冲咖啡器具卖到美国')。"
    "保留原产品/品类不变, 不要解释、不要加引号, 只通过 rewrite_sentence 返回改写后的整句。")

def rewrite_with_region(sentence, region):
    """把目标地区融入需求句, 保证返回句一定包含该地区; region 空则原样返回。
    LLM 偶尔照抄原句(不写入地区), 故事后校验: 返回句不含地区就机械补全。"""
    s = (sentence or "").strip(); rg = (region or "").strip()
    if not s or not rg or rg in s:    # 空, 或句中已含该地区 → 无需改写
        return s
    d = ask_tool(_REWRITE.format(sentence=s[:200], region=rg),
                 "rewrite_sentence", "把目标市场写进需求句",
                 {"type": "object", "properties": {"sentence": {"type": "string"}},
                  "required": ["sentence"]}) or {}
    out = (d.get("sentence") or "").strip()
    if out and rg in out:             # LLM 改写且确实写进了地区
        return out
    return f"{s},销往{rg}"            # 兜底: 保证句中一定含地区


# ========== 信源发现: 规划地区查询 + 对发现的域名分层 ==========
_PLAN_SOURCES = ("用户想做这门跨境生意: {sentence}\n"
    "你要为它规划【目标市场 + 该生意要搜的情报查询】。\n"
    "1) 判断目标地区/国家(用户说哪就是哪;没明说则按品类推断其主要市场)与该地区官方/媒体最常用语言"
    "(例:墨西哥=西语,中东=英语或阿拉伯语,欧盟=英语+当地语,美国=英语,巴西=葡语)。\n"
    "2) products: 提取该生意【销售的产品/品类】纯品类词(如'LED照明灯具''家具';去掉地区/出口/进口/关税/认证等非品类词)。"
    "若需求只是泛市场要素(如'进口关税''NOM认证''海关清关')、没有具体品类, products 留空数组。\n"
    "3) 用该地区本地语言生成 5-8 条搜索查询, 两类混合:\n"
    "   - 【产品专属】(多数, 仅当 products 非空): 含具体产品词+市场意图(如 'iluminación LED importación México NOM arancel'), 搜该品类的关税/认证/准入情报;\n"
    "   - 【横向宏观】(2-3 条): 不含具体产品, 搜该国普遍贸易变动(通用关税体系/海关法/进口通则/电商平台规则)。\n"
    "查询要具体、能命中该国官方机构站与权威/行业媒体。")
_PLAN_SCHEMA = {
    "type": "object",
    "properties": {
        "region": {"type": "string", "description": "目标地区/国家(中文)"},
        "language": {"type": "string", "description": "该地区官方/媒体主要语言(中文描述,如'英语/阿拉伯语')"},
        "queries": {"type": "array", "items": {"type": "string"}, "description": "5-8 条该地区本地语言的搜索查询(产品专属为主 + 2-3 条横向宏观)"},
        "products": {"type": "array", "items": {"type": "string"}, "description": "该生意销售的产品/品类纯品类词(中文);泛市场需求(只关税/认证/海关)留空数组"},
        "country_codes": {"type": "array", "items": {"type": "string"}, "description": "目标地区的 ISO 3166 两字母国家码(小写)。如中东=['ae','sa','qa','om','bh','kw'],墨西哥=['mx'],欧盟主要国=['de','fr','it','es'],美国=['us']"},
    },
    "required": ["region", "language", "queries", "country_codes"],
}

def plan_sources(sentence):
    """LLM 规划:目标地区 + 本地语言 + 用于发现官方/权威信源的搜索查询。"""
    d = ask_tool(_PLAN_SOURCES.format(sentence=(sentence or "")[:200]),
                 "plan_source_search", "规划该生意目标市场的信源搜索", _PLAN_SCHEMA) or {}
    ccs = _clean_codes(d.get("country_codes"))
    return {"region": (d.get("region") or "").strip(),
            "language": (d.get("language") or "").strip(),
            "queries": _clean_words(d.get("queries"), 8),
            "products": _clean_words(d.get("products"), 6),
            "country_codes": ccs}

_CLASSIFY_SOURCES = ("下面是为某跨境生意搜索到的一批候选信息源(域名 | 标题 | 摘要)。\n"
    "为每个域名判定它作为【该生意情报源】的类型与可信度等级:\n"
    "- official: 政府/海关/部委/官方公报等官方机构\n"
    "- authority: 权威财经/行业媒体、知名行业机构或协会\n"
    "- local: 地方媒体、小型垂直站\n"
    "- self: 自媒体/博客/论坛/聚合站/电商工具站(可信度最低);无法判断的也归 self\n"
    "并给一个简短中文名称。\n候选:\n{items}")
_CLASSIFY_SOURCES_SCHEMA = {
    "type": "object",
    "properties": {
        "sources": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "domain": {"type": "string"},
                    "tier": {"type": "string", "enum": ["official", "authority", "local", "self"]},
                    "name": {"type": "string", "description": "简短中文名称"},
                },
                "required": ["domain", "tier", "name"],
            },
        },
    },
    "required": ["sources"],
}

def classify_sources(items, region=""):
    """items=[{domain,title,snippet}] -> {domain: {tier, name}}(LLM 只对'看得见的域名'分层)。
    region: 目标地区;非该地区的官方站不判 official,避免「美国站冒充中东本地官方」的地区错配。"""
    if not items:
        return {}
    lines = [f"- {it['domain']} | {(it.get('title') or '')[:50]} | {(it.get('snippet') or '')[:80]}" for it in items[:60]]
    hint = (f"\n\n【关键】本次目标地区是「{region}」。只有【{region}本地】的官方机构(该国海关/部委/官方公报)才判 official;"
            f"其他国家或地区的政府/机构站(如别国的 .gov,即使权威可信)最多判 authority,绝不判 official。") if region else ""
    d = ask_tool(_CLASSIFY_SOURCES.format(items="\n".join(lines)) + hint,
                 "classify_sources", "对候选信源域名分层", _CLASSIFY_SOURCES_SCHEMA) or {}
    out = {}
    for s in (d.get("sources") or []):
        dom = (s.get("domain") or "").strip()
        if dom:
            out[dom] = {"tier": s.get("tier") or "self", "name": (s.get("name") or dom).strip()}
    return out


# ========== Phase B: 付费深度分析(关联 + 时间轴) ==========
_CORRELATE = ("你是跨境外贸情报分析师, 服务卖家「{topic}」。下面是本批抓取的情报(序号 | 时效 | 信源 | 标签 | 标题 —— 摘要 || so_what)。\n"
    "做【当前决策分析】, 回答\"今天要不要动、先动哪里\"。规则:\n"
    "1. 关联依据是【同一个经营动作】: 把'需要一起处理'的情报归到一条决策项, 而不是'话题相似'就堆一起。\n"
    "2. 每条决策项: 决策主题、当前判断(基于情报事实)、影响的业务环节/对象、处理优先级、建议动作。\n"
    "3. 【建议动作必须用条件句】: 系统不知道用户实际在售SKU与合规现状, 写'若…则建议…', 不要命令式断言。\n"
    "4. 【优先级要有依据】: 综合 信源权威度(官方>权威>地方>自媒体)、时效紧迫、是否临近生效, 取 高/中高/中/低。\n"
    "5. judgment/impact 只陈述情报事实; action 是据此推断建议。不要编造情报里没有的数字或日期。\n"
    "6. 优先把【因果链】和【风险】单独成条, 别让'同主题归堆'淹没真正要紧的动作。\n"
    '只输出 JSON: {{"conclusion":"2-3句总体决策结论: 本批最该先动什么、风险集中在哪", '
    '"decisions":[{{"theme":"决策主题", "judgment":"当前判断", "impact":"影响对象/环节", "priority":"高|中高|中|低", "action":"若…则建议…的条件句", "items":[序号]}}]}}\n'
    "情报列表:\n{items}")

def correlate_items(topic, items):
    """当前决策分析(动作化): items=[{title,summary,recency,source,tags,so_what,item_id}]
    -> {conclusion, decisions:[{theme,judgment,impact,priority,action,items:[1起步序号],item_ids:[稳定id]}]}。
    LLM 返回 1 起步序号; 这里翻译回稳定 item_id, 下游按 id 映射, 不受列表顺序/过滤差异影响。"""
    used = items[:40]
    lines = []
    for i, it in enumerate(used, 1):
        sw = (" || so_what: " + (it.get("so_what") or "")[:80]) if it.get("so_what") else ""
        lines.append("[%d] (%s | %s | %s) %s —— %s%s" % (
            i, (it.get("recency") or "")[:16], it.get("source", ""), (it.get("tags") or "")[:40],
            it.get("title", ""), (it.get("summary") or "")[:220], sw))
    out = ask_json(_CORRELATE.format(topic=topic, items="\n".join(lines))) or {}
    for d in (out.get("decisions") or []):
        ids = []
        for n in (d.get("items") or []):
            if isinstance(n, int) and 1 <= n <= len(used):
                iid = used[n - 1].get("item_id")
                if iid:
                    ids.append(iid)
        d["item_ids"] = ids
    return out

_TIMELINE = ("你是跨境外贸情报分析师, 服务卖家「{topic}」。今天是 {today}。下面是本批情报(序号 | 日期 | 标题 —— 摘要)。\n"
    "做【未来决策时间轴】, 服务\"未来什么时候要准备\"。规则:\n"
    "1. 每个节点尽量提取【生效日 effective_date】(该规则/政策实际开始执行的日期, YYYY-MM-DD 或 YYYY-MM); 情报没写明确生效日就【留空】, 不要猜。\n"
    "2. status: effective=已生效/当前必须遵守; upcoming=尚未生效、需提前准备; trend=没有具体日期的结构性趋势判断。\n"
    "3. significance 写成它驱动的【决策】: 已生效→现在是否合规/有无存量风险; 即将生效→何时启动准备、要不要排预算; 趋势→未来是否调整模式/渠道/供应链。\n"
    "4. 不要编造情报里没有的日期或数字。\n"
    "5. trend 类最多 3 条, 简短标注为研判; 合并重复事件, 只留真正节点。\n"
    '只输出 JSON: {{"nodes":[{{"date":"事件日", "effective_date":"生效日或空", "title":"事件", "significance":"它驱动的决策", "status":"effective|upcoming|trend", "items":[序号]}}], '
    '"trajectory":"2-4句总体走势研判"}}\n'
    "情报列表(按时间):\n{items}")

def timeline_items(topic, items, today=""):
    """未来决策时间轴: items 已按时间排序 -> {nodes:[{date,effective_date,title,significance,status,items:[1起步],item_ids:[稳定id]}], trajectory}。
    分层(已生效/即将生效/趋势)由下游在请求时按 effective_date vs 当天 计算, 缓存再老也新鲜。"""
    used = items[:40]
    lines = []
    for i, it in enumerate(used, 1):
        d = it["date"].isoformat() if it.get("date") else ((it.get("recency") or "")[:16])
        lines.append("[%d] (%s) %s —— %s" % (i, d, it.get("title", ""), (it.get("summary") or "")[:200]))
    out = ask_json(_TIMELINE.format(topic=topic, today=today, items="\n".join(lines))) or {}
    for n in (out.get("nodes") or []):
        ids = []
        for k in (n.get("items") or []):
            if isinstance(k, int) and 1 <= k <= len(used):
                iid = used[k - 1].get("item_id")
                if iid:
                    ids.append(iid)
        n["item_ids"] = ids
    return out

_INTERPRET = ("你是跨境外贸情报分析师, 服务卖家「{product}」。下面是本批情报(序号 | 标题 —— 摘要)。\n"
    "逐条判断【对做{product}的卖家】:\n"
    "1. so_what: 1-2句, 这条对该产品的关键事实/动作含义; 用条件句(若…则建议…), 禁命令式断言; 关联弱就写\"与该产品关联弱\"。\n"
    "2. quadrant: 基于对该产品的【重要性×紧急性】, 从这4个里选1个: 重要紧急 / 重要不紧急 / 不重要紧急 / 不重要不紧急。\n"
    '只输出 JSON: {{"interpretations":[{{"item":序号, "so_what":"...", "quadrant":"重要紧急"}}]}}\n'
    "情报列表:\n{items}")

_QUADS = {"重要紧急", "重要不紧急", "不重要紧急", "不重要不紧急"}
_INTERPRET_BATCH = 50

def interpret_items(product, items):
    """per-(用户×情报)解读: items=[{title,summary,item_id,...}] -> [{item_id, so_what, quadrant}]。
    不设条数上限: 分批喂(每批 _INTERPRET_BATCH)避免单 prompt 过大/输出截断, 每条都覆盖。"""
    res = []
    for start in range(0, len(items), _INTERPRET_BATCH):
        res.extend(_interpret_chunk(product, items[start:start + _INTERPRET_BATCH]))
    return res

def _interpret_chunk(product, used):
    """单批解读: LLM 返回 1 起步序号; 在本批内翻译回稳定 item_id, 不受列表顺序影响。"""
    if not used:
        return []
    lines = []
    for i, it in enumerate(used, 1):
        lines.append("[%d] %s —— %s" % (i, it.get("title", ""), (it.get("summary") or "")[:220]))
    out = ask_json(_INTERPRET.format(product=product, items="\n".join(lines))) or {}
    res = []
    for r in (out.get("interpretations") or []):
        n = r.get("item")
        if not isinstance(n, int) or not (1 <= n <= len(used)):
            continue
        iid = used[n - 1].get("item_id")
        if not iid:
            continue
        q = r.get("quadrant") or ""
        res.append({"item_id": iid, "so_what": (r.get("so_what") or "").strip(),
                    "quadrant": q if q in _QUADS else ""})
    return res


if __name__ == "__main__":
    print(f"EMBED_BACKEND={EMBED_BACKEND} | SUMMARIZE_BACKEND={SUM_BACKEND}")
    print("embed dim:", len(embed("墨西哥 关税 鞋类")))
    s = summarize("Mexico aplica arancel global de 33.5% a mercancias de China por mensajeria desde el 15 de agosto de 2025, antes 19%; EEUU y Canada exentos.",
                  source="test", recency="2025-08-15")
    print(f"[{s.get('_backend')} {s.get('_seconds')}s] {s.get('title_zh')} | {s.get('summary_zh','')[:60]}")
