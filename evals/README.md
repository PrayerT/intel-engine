# evals/ — 黄金评测集

对跨境政策情报监测引擎核心管道的离线回归评测。**无副作用**：只 `import backends` 逐条调用，
不写任何生产库（radar.db / subs.db），可在本地或 VPS（只读）运行。

## 立场 / 人设

所有 `expected_quadrant` / `expected_relevance` 都按 **「出口墨西哥的 LED 照明灯具卖家（兼营美线）」** 的立场标注。
象限评测传给 `interpret_items` 的产品串默认 `"墨西哥 LED照明灯具"`；相关性锚点文本见 `run_eval.ANCHOR_TEXT`。

## 被测管道

| 阶段 | 被测函数 | 指标 |
|---|---|---|
| Tier1 闸门 | `backends.classify_trade(title, snippet)` → `is_trade` | precision / recall / F1 |
| 产品锚点相关性 | `pipeline._filter_decide(scope, item_emb, [锚点])`（生产 `THETA=0.45`） | keep/drop 准确率 |
| per-用户象限 | `backends.interpret_items(product, items)` → `quadrant` | 精确一致率 + 重要性轴/紧急性轴一致率 |
| 红方审稿去噪 | `referee.evaluate(product, item)` → `verdict`（三裁判投票，≥2 kill 即毙） | 放行存活率（好稿保留）+ 毙除召回率（噪声拦截）|
| （预留）T+24h 捕获延迟 | — | 需接实时管道入库时间戳，离线评测不计算，仅占位 |

**红方验收口径**：`expected_referee=="kill"` 的噪声（旧闻重发 / 无信源传闻 / 越品类）**必须被毙**（毙除召回率）；
`label=positive` 且 `expected_relevance=="keep"` 且未标 kill 的好稿**不得被误毙**（放行存活率应≈1.0）。
闸门 `reject` 与上游相关性已 `drop`（未另标 kill）的条目不进红方、跳过。每条 = 3 次裁判短调用，**需 API key**（无 key 结果无意义）。

## 数据集 `golden_set.jsonl`

一行一条 JSON。25 条正样本 + 15 条负样本。字段：
`id, title(源语言), summary(中文事实, 兼作 classify 的 snippet 与 interpret 的 summary),
source_url, published_at, effective_at, vertical(mexico-led/通用外贸), label(positive/negative),
expected_gate(accept/reject), expected_scope(horizontal/vertical/""),
expected_relevance(keep/drop/""), expected_quadrant(四象限/""), expected_referee(kill/""),
rationale, synthetic(bool), capture_latency_hours(null 预留)`。

- **正样本（25）**：真实发生、系统必须报出的政策事件。每条 URL/发布日/生效日均经 WebSearch/WebFetch 核实
  （墨西哥 2026 关税法/海关法改革、courier 33.5%、RFC 代扣、PROY-NOM-034 LED 能效草案；美国 de minimis 取消(对华/全球)、
  对等关税、日内瓦休战、232 钢铝/半导体、301、纸盘双反；欧盟 CBAM、150€ 免税取消；中国 15 号公告；越南 40% 转运；
  印度 LED-BIS/铝箔反倾销；巴西/泰国/马来低值包裹税；加拿大对华附加税等）。
  其中非 LED 品类事件（钢铝/纸盘/铝箔/半导体…）标 `expected_relevance=drop`、不判象限——它们过全局闸门(gate=accept)
  但应被产品锚点相关性闸过滤，考察「监测广度 × per-用户收口」。
- **负样本（15）**，四类噪声：① 一年以上旧闻当新增（`stale-*`，过闸但应被时效裁判 kill）；
  ② 与 LED 品类无关（墨西哥鞋类/纺织，`relevance=drop` 应被相关性闸 kill）；
  ③ 自媒体无信源转抄传闻（`rumor-*`，过闸但应被信源/可信度裁判 kill）；
  ④ 纯 PR/软文与非外贸噪声（新品/融资/展会/政治/体育/社会/犯罪/娱乐，闸门即判 `is_trade=false` → reject）。
  合成噪声条目标 `synthetic=true`、无 URL；旧闻/与品类无关的底层事件是真实历史事件。

## 跑基线

需要 LLM 后端。本仓库 `backends.py` 从环境变量或同目录 `.env` 读取
`DEEPSEEK_API_KEY`（闸门/象限）与 `SILICONFLOW_API_KEY`（bge-m3 向量，相关性子集用）。

```bash
# 有 key 的环境(本地已配置好, 或 VPS 上 /root/intel-engine/.env —— 只读运行, 不落库)
cd intel-engine
python3 evals/run_eval.py                        # 全部子集
python3 evals/run_eval.py --subset gate          # 只闸门 precision/recall
python3 evals/run_eval.py --subset quadrant      # 只象限一致率
python3 evals/run_eval.py --subset relevance      # 只产品锚点相关性(需 SILICONFLOW key)
python3 evals/run_eval.py --subset referee        # 只红方审稿(三裁判投票, 需 DeepSeek key)
python3 evals/run_eval.py --json /tmp/eval.json   # 结果落 JSON
python3 evals/run_eval.py --product "墨西哥 户外照明"   # 换立场跑象限
```

无 key 时：`classify_trade`/`interpret_items` 内部 `ask_json` 捕获异常返回 `{}`，
所有条目会被判为 `is_trade=false`（结果无意义）。此时请到有 key 的环境跑；
**VPS 仅做只读运行**（该评测器不写任何库，安全）。

## 跑单元测试

```bash
python3 -m pytest evals/run_eval_test.py -q
```

用 monkeypatch 打桩 `backends`，**不打网络**：校验数据集完整性（字段/枚举/四类负样本齐全）、
`precision/recall`、象限精确与单轴一致率、相关性 keep/drop（复用真实 `pipeline._filter_decide`）。
