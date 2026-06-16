# 多句累积需求 + LLM 自定圈数图 + Dashboard 单按钮 —— 设计

日期:2026-06-17
状态:已与用户确认设计方向,待写实现计划

## 1. 目标与背景

把"需求"从**单句覆盖**升级为**多句累积、可逐条删除**;关键词分析图从固定两层升级为**LLM 自行判定圈数 + 前端逐圈可读性适配**的融合大图;Dashboard 的内联编辑表单收缩为**一个按钮**。进入分析页**登录前置**,新老用户走同一条路。

当前实现(已核对,带来源):

- 单句流程:`CustomizePage` 输入一句 → `GET /api/analyze?q=单句`(`backends.py:198` `analyze_demand`,返回 `{roots, groups:[{root,refine,relate,hidden}]}`)→ 存 `localStorage.customRadar.query`(单句,`CustomizePage.tsx:802`)→ `nav('/login?kw=主根词')`(`CustomizePage.tsx:815`)。
- `LoginPage` 读 `customRadar.query` → `subscribe(addr, query, '')` → `/dashboard?email=`(`LoginPage.tsx:20-28`)。
- 后端 `save_sub(email, region, keywords_text)` 是 **INSERT OR REPLACE**(`web.py:111-118`),`query_text` 为单句、既当 `topic` 显示又喂 `embed`/`populate_sub`。每次订阅是**覆盖**,无累积。
- `subs` 表列:`sub_id, channel, user_addr, regions, keywords, query_text, emb, status, expanded, expand_note, last_crawl`(`web.py:115`)。
- `populate_sub(email, query_text)`(`pipeline.py:99`)调 `discover_sources(query_text)`(`discover.py:137`,签名 `discover_sources(sentence, per_query=8)` → `{region, sources, candidates}`)做一次发现+抓取;`refresh_all` 用存储的 `query_text` 回调它(`pipeline.py:130-139`)。
- `api_dashboard(email)`(`web.py:500`)返回 `topic = sub["query_text"]`(`web.py:563`)。
- Dashboard 右栏 = `ManageAside`(地区+关键词内联编辑表单,`ManageAside.tsx`)+ `SourcePanel`(`Dashboard.tsx:103-106`)。
- `api.ts` `subscribe(email, keywords, region)` POST form-urlencoded 到 `/subscribe`(`lib/api.ts:40-47`)。

## 2. 已锁定的设计决策

1. **需求存储:服务端为准**。句子列表存进订阅(后端加列 + 回传)。登录恒在,句子从服务端 hydrate,不再用 localStorage 暂存。
2. **多句呈现:融合成一张大图**。所有句子融成一张关键词网络,根词跨句去重后合并;删任一句 → 整图从前端缓存重算。
3. **Dashboard 只留一个按钮**:删掉 `ManageAside` 编辑表单,换成「管理我的需求 →」按钮跳 `/customize?email=`;`SourcePanel` 保留;地区由 AI 按句子自动判定,不再手填。
4. **无上限**:句子数、根词数均无上限。
5. **进分析界面登录前置**:`/customize` 缺 email 一律先去 `/login`;新老用户同一条流程,无分支。
6. **LLM 自定圈数 + 前端逐圈可读性适配**:LLM 管语义(几圈、每圈放哪些词),前端管像素(每圈半径/角距/字号/溢出适配)。

## 3. 数据模型(后端 `subs` 表)

新增一列 `sentences`(JSON 数组),作为**唯一真相源**;`query_text` 退化为派生值 `"\n".join(sentences)`,继续承担:`embed()` 向量、`populate_sub` 抓取输入、`refresh_all` 复爬输入、`topic` 来源。

```
subs: ... query_text TEXT,  sentences TEXT,  ...
```

- 通过现有 `_ensure_schema()` 的 `ALTER TABLE subs ADD COLUMN`(`web.py:34` 同款 try/except 幂等加列)补 `sentences TEXT`。
- 旧行 `sentences` 为空时,读取处按 `[query_text]` 兜底兼容。

## 4. 后端改动

### 4.1 `save_sub`(`web.py:111`)
签名 `save_sub(email, region, sentences: list)`。

- `sentences = [s.strip() for s in sentences if s.strip()]` 去空白去重,**无上限**(去掉任何 `[:N]`)。
- `query_text = "\n".join(sentences)`;`emb = embed(query_text)`。
- 写 `sentences` 列(`json.dumps(sentences, ensure_ascii=False)`)。
- 仍是 `INSERT OR REPLACE`,键 `(channel, user_addr)`——前端每次发**完整列表**,增删句天然是"发新完整列表覆盖",后端不做差量。
- `regions` 存 `[region]`(region 可为空字符串,见 4.5)。

### 4.2 `POST /subscribe`(`web.py:660`)
- 多读字段 `sentences`(`\n` 分隔),`sentences = [..]`;缺失时回退老的单 `keywords`(向后兼容)。
- 调 `save_sub(email, region, sentences)`,然后 `populate_sub(email, query_text)`(`query_text` 由 `save_sub` 同口径拼;此处传 `"\n".join(sentences)`)。
- 校验:至少一句非空才接受;否则 400。

### 4.3 `populate_sub`(`pipeline.py:99`)—— 逐句发现 + 合并
- 内部 `sentences = [s for s in query_text.split("\n") if s.strip()]`(保持签名 `populate_sub(email, query_text)` 不变,`refresh_all` 无需改)。
- 逐句 `discover_sources(句)`,跨句合并:`sources` 按 `domain` 去重、`candidates` 按 `url` 去重。
- 对合并后的候选**只爬一次**(复用 `_process_disc`,`pipeline.py:116-118` 的 `ThreadPoolExecutor` 不变)。
- `note` = 各句 `region` 并集(如 "墨西哥/美国/巴西 共 N 源");`expanded` = 合并后 source 名。
- 无源时回退老路径(`expand_keywords` + Google News)不变。
- **无句子上限**:抓取成本随句数线性增长,但为带状态轮询的后台异步任务,不阻塞 UX。

### 4.4 新增 `GET /api/requirements?email=`(`web.py` do_GET 路由,`/api/dashboard` 旁)
- 轻量返回 `{exists, sentences: [...], status}`,供 `/customize` 回填历史句子。
- **不复用 `/api/dashboard`**:那条会触发付费增益线程 `_enrich_paid`(`web.py:516`)+ 全量 item 映射,太重。
- 读 `find_sub(email)`,解析 `sentences` 列(空则 `[query_text]` 兜底)。

### 4.5 `api_dashboard`(`web.py:500`)
- `topic` 不再直接吐带换行的 `query_text`:改为 `sentences[0]`;`len(sentences) > 1` 时 `f"{首句} 等{n}条需求"`。后端算好,`IdentityBand` 不动。
- `regions`:region 由 AI 按句判定、不再手填,前端不再消费 `regions`(原唯一消费者 `ManageAside` 被删),故 `regions` 存空亦可,不影响显示。

### 4.6 `analyze_demand`(`backends.py:198`)—— LLM 自定圈数(重写结构)
固定三桶 `{root, refine, relate, hidden}` → **变长圈数组**,由 LLM 按需求复杂度自定:

```json
{
  "roots": ["墨西哥", "鞋子"],
  "groups": [
    {
      "root": "墨西哥",
      "rings": [["DOF公报","海关"], ["LIGIE税率","原产地证"], ["IMMEX","OXXO支付"]],
      "blindspots": ["IMMEX","OXXO支付"]
    }
  ]
}
```

- `rings` 数组长度 = 圈数,LLM 决定(简单 1–2 圈,复杂 3+ 圈)。由内到外语义从"核心细化"过渡到"外围关联/盲点"。
- `blindspots` = 盲点词(amber),可落在任意圈;盲点降为词属性,不再是独立桶。
- 重写 `_ANALYZE` prompt 与 `_ANALYZE_SCHEMA`(在 `backends.py:198` 之上);`refine/relate/hidden` 退役。
- 健壮性:`rings` 缺失/空 → 至少给 1 圈兜底;每圈词数不强制限制,但前端做可读性适配(见 5.3)。

## 5. 前端改动

### 5.1 路由守卫(登录前置)
- `/customize` 进入时取 email(`?email=` 或 `localStorage.intelEmail`);**缺 email → `nav('/login')`**。
- 首页/Header 现有指向 `/customize` 的 CTA 不用改,自动被守卫导到登录。

### 5.2 `LoginPage`(`LoginPage.tsx`)—— 只收邮箱
- 提交:存 `localStorage.intelEmail` → `nav('/customize?email='+encodeURIComponent(addr))`。
- **删除**:原 `subscribe(...)` 调用、读 `customRadar`、跳 `/dashboard` 的逻辑(`LoginPage.tsx:20-28`)。
- 文案改为"登录后去描述/管理你的需求"。

### 5.3 `CustomizePage`(`CustomizePage.tsx`)—— 多句累积管理面 + 圈结构图
分析页成为需求的**唯一管理面**,email 恒在。

**句子列表 + 增删**
- 进入即 `GET /api/requirements?email=` 回填历史句子(新用户=空)。
- 图上方"句子列表面板":逐句展示 + 🗑 删除;底部常驻"➕ 再加一句"输入框。
- **加一句**:输入 → 跑完整电影动画(碎纸→清洗→逐圈发射)→ 落到**更新后的融合大图**;追加进列表。
- **删一句**:无动画,从前端缓存重算融合大图、平滑重排。

**逐句分析 + 融合(无 API 浪费)**
- 复用 `GET /api/analyze?q=单句` 不变;前端**逐句缓存**分析结果(`Map<sentence, AIData>`)。
- 合并:遍历各句 groups,按根词 label 去重(先出现者保留);同名根词**逐圈 union**(第1圈并第1圈…,词去重),保留最大圈深;`blindspots` 取并集;**无根词上限**。
- 删句 = 丢该句缓存 → 从剩余缓存重新合并(零 API,瞬时)。加句 = 仅 1 次 API。
- `buildGraphFromAI` 的 `groups.slice(0,4)`(`CustomizePage.tsx:369`)与根词 `slice` 移除。

**圈结构图(`assemble` + 渲染引擎重写)**
当前节点用 `gen: 1|2 + role` + 固定 `innerR/radius` 两半径(`CustomizePage.tsx:204-330, 818-852`)。改为 `ring: 0(根)|1|2|…`,布局对**每个圈**额外适配:
- **半径**:`r(ring) = innerR + ring * ringGap`;`ringGap` 按"最大圈深 + 容器半径"自适应,保证圈间纵向不挤、标签不叠。
- **每圈角向密度**:同圈节点在所属根词扇区内均分;角间距按该半径下弦长 ≥ 标签宽来定。某圈词太多放不下 → **缩字号(有下限)或溢出折到子圈**,不硬挤重叠。
- **字号**:根最大,逐圈递减并设下限(如 13→12.5→12…)。
- **关联强度→虚线**:由圈序号派生(第1圈最强最密,越外越疏),沿用 `dashFor`(`CustomizePage.tsx:388`)。
- 多根仍各占扇区(沿用现有扇区均分思路 `CustomizePage.tsx:296-322`),圈在扇区内由内向外铺。

**电影动画泛化**
- 原 `round1/round2` 两步(`Phase` 类型 `CustomizePage.tsx:42`,推进链 `753-767`)→ **逐圈发射**:`idle → shred → clean → 圈1 → 圈2 → … → web`。
- 发射步数 = LLM 定的圈数;每圈从父节点向外迸发,边随之生长(沿用 `NodeChip` 的 launch 偏移 + `motion.line` pathLength 生长,`CustomizePage.tsx:589-636, 1141-1188`)。
- `phase` 由"固定 round1/round2"改为"按圈数动态推进";`maxGen`(`CustomizePage.tsx:866`)改为 `maxRing`,控制当前可入场的最大圈。
- `prefers-reduced-motion` 仍直达 `web`。

**保存(email 恒在,不绕登录)**
- "保存我的雷达" → `subscribe(email, sentences)` → `nav('/dashboard?email='+email)`(删掉原 `nav('/login?kw=')` `CustomizePage.tsx:815`)。
- 信源发现 `GET /api/discover`(`CustomizePage.tsx:773`)沿用,**对当前新增的那一句触发**(展示用),累计展示已发现信源的并集;与后端 `populate_sub` 的逐句抓取语义一致。

### 5.4 `Dashboard`(`Dashboard.tsx`)—— 一个按钮
- 删掉 `ManageAside`(`Dashboard.tsx:104`),换成极简「管理我的需求 →」按钮(`<a href={'/customize?email='+email}>` 或小组件 `ManageButton`)。
- `SourcePanel` 保留(`Dashboard.tsx:105`)。
- 不再消费 `data.regions`。

### 5.5 `lib/api.ts`(`lib/api.ts:40`)
- `subscribe(email, keywords, region)` → `subscribe(email, sentences: string[], region = '')`:POST form 字段 `sentences = sentences.join("\n")`(form-urlencoded,CORS 简单请求不变)。
- 新增 `fetchRequirements(email): Promise<{exists:boolean; sentences:string[]; status?:string}>` 调 `GET /api/requirements`。
- 唯一旧调用方 `ManageAside` 正被删,改动面干净;`LoginPage`/`CustomizePage` 改用新签名。

### 5.6 localStorage
- **删除** `customRadar` 暂存(email 恒在,句子从服务端 hydrate)。
- 保留 `intelEmail`(Header/Dashboard 读取)。

## 6. 闭环数据流(统一一条)

```
登录收邮箱(/login) → /customize?email=
  → GET /api/requirements 回填历史句(新用户=空)
  → 增/删句(逐句 /api/analyze 缓存 + 前端融合成圈结构大图)
  → 保存:subscribe(email, sentences[]) → POST /subscribe
        → save_sub 写 sentences 列 + query_text 派生
        → populate_sub 逐句 discover_sources + 合并去重 + 抓取入库
  → /dashboard?email=(轮询 status 直到 ready)

老用户:/dashboard → [管理我的需求] → /customize?email= → 同上
缺 email 进 /customize → 守卫导到 /login
```

## 7. 边界与健壮性

- 句子 / 根词 / 圈数均**无上限**;句子多时图变密但 `assemble` 自适应铺排 + 逐圈可读性适配兜底。
- 空句子列表 → "保存"禁用。
- `analyze` 单句失败 → 该句回退本地预设规则(沿用现有 `aiError` 兜底 `buildGraph`,`CustomizePage.tsx:685-689`),不阻断其他句。**本地预设需适配圈结构**:`buildGraph`/`mapFor`/`PRESET`/`POOL_*`(`CustomizePage.tsx:95-196`)的三桶映射为三圈——`refine→圈1`、`relate→圈2`、`hidden→圈3` 且标 blindspot——使 `assemble` 全程只吃圈结构、不再有 refine/relate/hidden 旧形状。
- `sentences` 列旧行为空 → 读取处 `[query_text]` 兜底。
- `/api/requirements` 找不到订阅 → `{exists:false, sentences:[]}`,定制页按空列表起步。

## 8. 不做(YAGNI)

- 真实支付(假付费按用户要求先留)。
- 单句电影动画的"原地形变 morph"(改用"每加一句重放动画落到新大图")。
- 多地区独立 Dashboard 分区(region 已在信源/情报条目里携带)。
- 跨设备的未保存草稿同步(保存即写后端;未保存编辑仅留组件 state)。

## 9. 改动文件清单

后端:
- `web.py`:`_ensure_schema` 加 `sentences` 列;`save_sub` 改签名+无上限;`POST /subscribe` 读 `sentences`;新增 `GET /api/requirements`;`api_dashboard` 的 `topic`。
- `backends.py`:`analyze_demand` + `_ANALYZE` + `_ANALYZE_SCHEMA` 重写为圈结构。
- `pipeline.py`:`populate_sub` 逐句发现+合并抓取。

前端:
- `src/pages/CustomizePage.tsx`:多句列表/增删、登录守卫、逐句缓存融合、圈结构 `assemble`+渲染+逐圈可读性适配、动画泛化、保存直连 subscribe。
- `src/pages/LoginPage.tsx`:只收邮箱 → 跳 `/customize`。
- `src/pages/Dashboard.tsx`:`ManageAside` → 单按钮。
- `src/components/ManageAside.tsx`:删除(或保留文件但不再引用)。
- `src/lib/api.ts`:`subscribe` 改签名 + 新增 `fetchRequirements`。
