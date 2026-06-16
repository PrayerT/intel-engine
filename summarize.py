#!/usr/bin/env python3
"""墨情局管道核心：把任意语种公开原文 -> 合规原创中文情报条目(JSON)。
合规要点：用本地 Ollama，要求'用自己的话重述、禁止逐句翻译/复制正文'，只输出结构化字段。"""
import json, urllib.request, sys, time

OLLAMA = "http://127.0.0.1:11434/api/generate"

PROMPT = """你是资深跨境电商情报分析师，服务想做墨西哥/拉美市场的中国卖家。
基于下面这段【原文事实】，用你自己的话产出一条中文情报，严禁逐句翻译或复制原文正文。
只输出 JSON，字段如下：
- title_zh: 原创中文标题(<30字，点出对卖家的关键含义)
- summary_zh: 120-220字原创中文要点提炼(你自己组织语言，可含数字/日期，但不得照抄原文句子)
- so_what_for_seller: 对中国卖家的2-3句可执行启示
- tags: 字符串数组(如 关税/RFC/TikTokShop/选品/物流)
- confidence: 高/中/低
- needs_official_verify: 布尔值(政策/税率/费率/截止日类=true)

【来源】{source} | {url} | 时效:{recency}
【原文事实】
{body}
"""

def summarize(body, source="", url="", recency="", model="qwen3.5:9b"):
    # qwen3 系为思考型模型：必须 /no_think + think=False，否则 format=json 返回空且极慢(70-117s)
    prompt = "/no_think " + PROMPT.format(source=source, url=url, recency=recency, body=body[:4000])
    payload = {"model": model, "prompt": prompt, "stream": False, "think": False,
               "format": "json", "options": {"temperature": 0.3}}
    req = urllib.request.Request(OLLAMA, data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json"})
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=180) as r:
        resp = json.load(r)
    dt = time.time() - t0
    try:
        item = json.loads(resp["response"])
    except Exception:
        item = {"_raw": resp.get("response", "")[:500], "_parse_error": True}
    item["_model"] = model
    item["_seconds"] = round(dt, 1)
    return item

if __name__ == "__main__":
    # 真实西语素材(Infobae 关税新闻的事实要点，非逐句，用于实测翻译+摘要+合规)
    sample_es = ("El gobierno de Mexico publico en el Diario Oficial de la Federacion un ajuste "
        "que, a partir del 15 de agosto de 2025, aplica una tasa global de 33.5% a las mercancias "
        "importadas mediante empresas de mensajeria y paqueteria provenientes de paises sin tratado "
        "de libre comercio con Mexico, como China. Antes la tasa era de 19%. Estados Unidos y Canada "
        "quedan exentos por el T-MEC. La medida afecta de lleno a plataformas como Temu, Shein y "
        "AliExpress que dependian del envio directo de paquetes de bajo valor.")
    out = summarize(sample_es, source="Infobae Mexico",
                    url="https://www.infobae.com/mexico/2025/07/29/...", recency="2025-08-15 生效")
    print(json.dumps(out, ensure_ascii=False, indent=2))
