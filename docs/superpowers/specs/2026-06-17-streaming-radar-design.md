# 雷达流式逐节点生长 — 设计

> 状态:设计已由探针端到端验证(TTFT 2.4s、逐行 ~150ms、CDN 不缓冲、行协议解析稳、产品/地区分离成立)。待用户审阅后 → plan → 实现。

**Goal:** 把关键词雷达从"等完整 analyze(~12s)再假发射"改为**真·流式逐节点生长**:LLM 一次连贯调用、`stream:true` 边生成边吐,后端按行经 SSE 推,前端 `EventSource` 收一行画一个节点——首帧 ~2s(根先出)、之后每 ~150ms 冒一个词、全程无长空档,直到 done。

**Architecture:** 新增行协议流式端点 `GET /api/analyze/stream`(SSE,`X-Accel-Buffering:no`);LLM 逐行输出 `ROOT|.. / WORD|..`,后端攒到 `\n` 即推一帧;前端增量建 `AIData`、节流重排(rAF)、靠 NodeChip 既有挂载动画实现"长出来",**删除假的 `revealRing` 定时发射**。函数调用版 `analyze_demand` 保留给回填(无需动画)。

**Tech Stack:** 后端 Python stdlib(`_post_stream` 流式 + ThreadingHTTPServer SSE);DeepSeek `stream:true`;前端 React 19 + EventSource + radar.ts。

---

## 1. 行协议(LLM 输出格式)

每行一个节点,管道符分隔,LLM 严格只输出这些行(无解释/markdown):
```
ROOT|product|<产品品类根词>
ROOT|region|<目标市场>|<ISO2国家码,可空>
WORD|<所属根词>|<圈号,1=最内圈>|<关键词>|<盲点:0或1>
```
- 输出顺序 = 视觉生长顺序:**先全部 ROOT 行**(若干 product 根 + 一个 region 根=目标市场),**再由内到外逐圈 WORD 行**。
- 约束:认证/关税/海关/平台/物流等市场词**只挂 region 根**,product 根只放品类/配件/规格;圈数 LLM 自定(1-3);盲点(用户没想到但高相关)标 1。
- 解析:`split('|')`;按前缀 + 字段数校验,**坏行直接跳过**(容错)。

## 2. 后端

### `backends.py`
- **`analyze_stream_lines(sentence, region)`** 生成器(由探针 `stream_probe_lines` 转正):用 `_post_stream`(已实现)调 DeepSeek `stream:true` + 上述行协议 prompt(`_ANALYZE_STREAM`),攒 `\n` 逐行 `yield`。prompt 在探针版基础上:region 根带国家码、强调盲点。
- **保留** `_post_stream`(已实现);**删除**探针 `_STREAM_PROBE`/`stream_probe_lines`(转正后)。
- **保留** `analyze_demand`(函数调用阻塞版)给回填用。

### `web.py`
- **`GET /api/analyze/stream?q=&region=`**:SSE 头(`text/event-stream` + `Cache-Control:no-cache` + `X-Accel-Buffering:no` + CORS),`for ln in analyze_stream_lines: write("event: line\\ndata: "+ln+"\\n\\n"); flush()`,末尾 `event: done`;异常推 `event: err`。
- **删除**两个探针端点 `/api/sse_probe`、`/api/stream_probe`。

## 3. 前端

### `frontend/src/lib/radar.ts`(新增纯函数,布局算法不动)
- **`parseStreamLine(line, acc)`**:把一行并入累积态 `acc`(`{order:string[], byRoot:Map}`):
  - `ROOT|product|X` → ensure group {root:X, kind:'product', rings:[], blindspots:[], countryCodes:[]}。
  - `ROOT|region|X|code` → ensure group kind='region',code 入 countryCodes。
  - `WORD|root|k|word|b` → ensure group(缺则按 product 兜底建),`rings[k-1].push(word)` 去重,`b==='1'` 则 blindspots.push。
  - 返回是否有变化(供节流判断)。
- **`accToAIData(acc)`**:产出 `{roots, groups, links}`,links=各 product 根 × 各 region 根(与 `mergeAnalyses` 同规则)。

### `frontend/src/pages/CustomizePage.tsx`
- **`streamAnalyze(sentence, region, onUpdate)`**:`new EventSource(API_BASE+'/api/analyze/stream?q=&region=')`;`acc` 初始化;`addEventListener('line', e => { parseStreamLine(e.data, acc); schedule(onUpdate(accToAIData(acc))) })`;`'done'`/`'err'` → close + resolve。`schedule` 用 rAF 节流(多行合并到一帧,避免每行都重排)。返回 Promise<AIData>(最终态)。
- **`runAnalyze(sentence, regions[])` 改造**:
  - 起 shred/clean 短动画(缩短)。
  - 对 regions **串行** streamAnalyze:每个 region 流式;`onUpdate` 把该 region 的部分态并入"本句累积 AIData"(`mergeAnalyses([...各 region 已得, 当前部分])`)→ `cacheRef.set(sentence, 合并)` + bump cacheVer → graph 增量重算 → 新节点挂载动画长出。
  - region 全部 done → 落最终态 → `setPhase('web')`。
  - **删除 `revealRing` 定时发射**:`revealRing` 恒 99(present 即显),节点"出现"由数据到达驱动;`prevIdsRef` 在流开始时快照,流入的新节点 isNew→走挂载动画。
- **回填**不变(用阻塞 `fetchAnalyze`,无动画,直接成图)。
- **降级**:`EventSource` error / 不支持 → 回退 `fetchAnalyze(sentence, region)`(阻塞)+ 直接成图。

## 4. 性能:节流重排
每行 bump 会触发 `graph`+`layoutGraph`(AABB 800 迭代)重算;52 行全重排会卡。**用 rAF 合并**:流入的行先并入 acc,`requestAnimationFrame` 内最多触发一次 `onUpdate`(~16-60ms 一帧),既保流畅又保连续生长(stream ~150ms/行,rAF 足够跟上)。

## 5. 测试
- **后端**:`/api/analyze/stream` 经 CDN curl,确认逐行到达(已由探针验证模式);行协议字段完整(region 带码、盲点有 1)。
- **前端(Playwright)**:输入显式句 → 首个根 chip ~2s 出现;节点持续增多(轮询 node 数单调上升、无长停顿);最终产品/地区分离 + 染色 + 连线正确 + 零重叠;多市场串行长出;EventSource 降级路径(模拟断流→回退阻塞)。

## 6. 不做(YAGNI)
- 不解析半成品 JSON(用行协议规避)。
- 回填不做流式动画(只新增句子流式)。
- 不做 token 级逐字动画(逐行/逐节点已够"连续")。

## 7. 清理
转正后删除:`/api/sse_probe`、`/api/stream_probe`、`_STREAM_PROBE`、`stream_probe_lines`、`sse_probe` 内联代码。
