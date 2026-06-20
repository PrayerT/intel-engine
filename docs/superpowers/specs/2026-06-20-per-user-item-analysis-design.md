# Per-情报 用户解读(sub_item_analysis)设计

> 状态:设计已与用户对齐,待用户复核 → writing-plans。
> 日期:2026-06-20

## 1. 问题与根因

前端「关键事实:」恒空、监测信源只有「地方」非 0。系统化调试定位到两类问题:

- **Bug 1(关键事实空)= 结构性根因。** `so_what` 现为 `items` 表一列(`engine.py:76`),**一条新闻一行、全体订阅者共享**。但"这条对你意味着什么"取决于读者的产品——同一条「小包 33.5% 关税」对鞋类卖家是"改清关/重算报价",对别的卖家可能无关。一行 `so_what` 不可能同时正确,所以它从入库(`pipeline._process_candidate:119` / `_process_disc:143` / `ingest_daemon._raw_from_classified:31` 都写 `so_what=""`)到富集(`engine.ensure_summary` 只回写 summary/title/tags,**不写 so_what**)始终为空。**so_what 存错了地方,应 per-(用户×情报)。**
- **Bug 2(信源全是地方)= 机械 bug,与架构正交。** `可信度` 是**信源**属性(对谁都一样),应留 `items`。但:(2a)实时摄取守护 `ingest_daemon._raw_from_classified` 与 pipeline 的 Google News 路径 `_process_candidate` 都**不写 `可信度:` 标签**(只有发现源 `_process_disc` 写);(2b)`engine.ensure_summary:170` 的 `UPDATE items SET tags=?` **整列覆盖**,把已有的 `可信度:`/`象限:` 标签冲掉。于是 `web.py:633` `_TIER_NUM.get(..., 2)` 全部回退默认 tier 2=地方。

## 2. 数据模型

### 新表(`subs.db`,挨着 `sub_items`/`sub_analysis`)

```sql
CREATE TABLE IF NOT EXISTS sub_item_analysis(
  sub_id TEXT, item_id TEXT, so_what TEXT, quadrant TEXT, ts REAL,
  PRIMARY KEY(sub_id, item_id));
```

- `so_what`:对**该订阅产品**的关键事实/意义(per-用户)。
- `quadrant`:重要×紧急象限,取值必须是这 4 个之一(对齐前端 `Quadrant` / `_quadrant_from_tags`):`重要紧急`/`重要不紧急`/`不重要紧急`/`不重要不紧急`。象限本身就是"优先级"那根轴,故不再单列 priority。

### 字段归属(切分确定)

| 字段 | 归属 | 说明 |
|---|---|---|
| title / summary(客观摘要) / source / recency / region / raw / emb | `items`(共享) | 对谁都一样 |
| **`可信度:` 标签** | `items`(共享) | 信源属性,**不下沉** |
| `象限:` 标签(全局) | `items`(共享,**降级为兜底**) | `classify_trade` 全局判定;免费/未富集时用 |
| **so_what** | `sub_item_analysis`(per-用户) | 本次新增落点 |
| **quadrant** | `sub_item_analysis`(per-用户) | 付费精判,覆盖全局兜底 |

`items.so_what` 列保留不删(避免连锁),仅不再作为权威来源。

## 3. 组件

### 3.1 `backends.interpret_items(product, items)` — 新增
镜像 `correlate_items`(`backends.py:473`)的范式:

- 入参:`product`(字符串,该订阅产品锚点);`items=[{title,summary,recency,source,item_id}]`。
- `used = items[:40]`,构造 1-based 编号行(`[i] 标题 —— 摘要`)。
- `ask_json(_INTERPRET.format(product=..., items=...))`,prompt 要求:站在"卖家做【{product}】"的视角,逐条给出 ①`so_what`(1-2句,对这个产品的关键事实/动作含义,条件句、禁命令式断言)②`quadrant`(从上述 4 值选一,基于"对这个产品的重要性×紧急性")。
- LLM 输出 `{"interpretations":[{"item":1起步序号, "so_what":"...", "quadrant":"重要紧急"}]}`。
- 用 `used[n-1]["item_id"]` 把 1-based 序号翻译回稳定 `item_id`(复用 correlate 的映射纪律,防位错),返回 `[{item_id, so_what, quadrant}]`(quadrant 不在 4 值内则丢弃该字段/置空)。

### 3.2 `analysis.py` — 新增 per-item 缓存读写
- `_product_for_sub(sub_id)`:从 `subs.products`(`json.dumps([...])`)读产品列表 join 成串;空则回退 `query_text`。
- `get_item_analysis(sub_id)` → `{item_id: {"so_what":..., "quadrant":...}}`(查 `sub_item_analysis`)。
- `build_item_analysis(sub_id)`:取本订阅**已有 summary** 的条目;筛出 `sub_item_analysis` 里**尚无行**的(增量,新条目也能补);`interpret_items(_product_for_sub, todo)` → `INSERT OR REPLACE` 进表。建表 SQL 同 `_save` 风格(`CREATE TABLE IF NOT EXISTS`)。
- `build(sub_id, topic)`:在 correlation/timeline 的 `if len(items) < 2: return` **早返回之前**调用 `build_item_analysis(sub_id)`——单条情报也要有 so_what,不受"关联需≥2条"的限制。
- `clear(sub_id)`:`DELETE` 时一并删 `sub_item_analysis`(为将来重爬失效兜底;当前 clear 无调用点,与 sub_analysis 行为一致)。

### 3.3 `web.py api_dashboard` — 读取端覆盖(前端零改动)
- 取 `ana = analysis.get_item_analysis(sub_id)`。
- 每条 intel:
  - `fact` = `ana[id]["so_what"]` 命中则用,否则 `""`(不再读 `items.so_what`,反正恒空)。
  - `quadrant` = `ana[id]["quadrant"]` 命中则用,否则回退 `_quadrant_from_tags(tags)`(全局兜底)。
- JSON 形状 `intel[].fact` / `intel[].quadrant` 不变,仅来源切换。React/`IntelEntry` 不动。

### 3.4 Bug 2 机械修复(正交)
- **2a 写 `可信度:`(forward):**
  - `ingest_daemon.layer_rss`:`feeds_with_rss()` 的 `f["tier"]` 透传——`it["tier"] = f.get("tier")`。
  - `ingest_daemon.layer_official`(DOF):`h["tier"] = "official"`(DOF=墨西哥官方)。
  - `ingest_daemon._raw_from_classified`:用 `pipeline._TIER_ZH` 把英文 tier→中文,`可信度:{zh}` 进 tags(无 tier 则不加)。
- **2b 富集不再覆盖标签:** `engine.ensure_summary`(170 行)`UPDATE tags` 改为**合并**:保留原 tags 里 `可信度:`/`象限:` 前缀项,再并入摘要返回的新分类标签(去重),而非整列替换。
- **2c 读时按域名兜底(修存量):** `web.py` 加 `_tier_zh_for_source(source_url)`:`urlparse` 取域名,查 `monitored_sources.tier`(`sources_store`);命中映射中文;`.gob.mx`/`dof.gob.mx`/`.gov` 启发式→`官方`;否则 `地方`。`api_dashboard` 里当 `_tier_zh_from_tags(tags)` 为空时用它,使存量无标签条目的信源分层立即正确(免 DB 迁移)。

## 4. 数据流

```
入库(daemon/pipeline): items 存客观面 + 可信度: + 象限:(全局兜底)
        │
付费打开 dashboard → _enrich_paid(后台):
   ensure_summary(逐条补 summary,保留可信度/象限标签)
   → analysis.build: correlation + timeline + build_item_analysis(逐条 per-用户 so_what/quadrant)
        │
api_dashboard 读: 客观面 from items;so_what/quadrant from sub_item_analysis(命中)否则兜底
        │
React 前端: fact / quadrant 形状不变
```

## 5. 兜底与失效
- 免费用户 / 未富集条目:`fact=""`,`quadrant` 用全局象限标签(热力图不空)。
- 信源分层:有 `可信度:` 标签用标签,否则按域名兜底。
- 失效:`clear()` 接上 sub_item_analysis;`build_item_analysis` 增量(新条目自动补行),与现有 sub_analysis 一致(产品变更不自动回溯重判,属已知限制)。

## 6. 成本
- `interpret_items` 每订阅**一次批量调用**(≤40 条),懒触发(仅付费、仅 `_enrich_paid`),与 `ensure_summary`/`correlate_items` 同成本量级。客观摘要仍共享(一条新闻摘一次),只有 so_what/quadrant per-用户。

## 7. 测试
- `interpret_items`:mock `ask_json` 返回带序号的 interpretations → 断言 1-based 序号正确映射回 item_id、越界/非整数序号被丢弃、quadrant 非法值被剔除。
- `build_item_analysis`:建临时 subs.db + radar.db,塞 2 条带 summary 的 sub_items,mock interpret → 断言 `sub_item_analysis` 落行;再跑一次断言增量跳过已有行。
- `ensure_summary` 标签合并:塞带 `可信度:官方`/`象限:重要紧急` 且无 summary 的条目,mock summarize 返回新 tags → 断言更新后 `可信度:`/`象限:` 仍在。
- `_tier_zh_for_source`:dof.gob.mx→官方;monitored_sources 命中→对应中文;未知→地方。

## 8. 非目标
- 不删 `items.so_what` 列、不动 React 组件结构、不动 HTML 渲染路径(`entry_html` 本就不显示 so_what)。
- 不做产品变更的自动回溯重判(与现有 sub_analysis 一致)。
- 优先级仍是模型判断,不做确定性算分(见 decision-analysis-reframe 决策)。
