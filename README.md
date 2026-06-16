# Intel Engine · 跨境情报引擎

面向中国跨境/外贸卖家的**需求驱动型情报平台**。卖家用一句话描述目标(如「我想出口小商品到中东」「想做美国的 3D 打印农场」),系统通过 **AI 全网搜索自动发现目标地区的权威信源**(政府海关、行业权威、本地媒体),持续监测并产出可信度分层的情报。

线上:<http://47.77.231.76/>

---

## 核心特性

- **关键词分析(/customize)** — 输入需求 → 碎纸机特效拆解 token → 清洗停用词 → 三轮扩展为关联网状图 → 保存为监测关键词。
- **AI 全网信源发现** — 需求 → LLM 规划目标地区 + 国家码 + 本地语言查询 → Tavily 海外原生搜索 → 目标地区政府域硬判官方 + LLM 地区感知分层 → 探活(TLS 容错 + RSS 探测)。**地区完全由用户输入决定,不写死、不设数量上限。**
- **两阶段异步发现** — `/api/discover` 秒回 `job_id`,后台持续探活,前端轮询 `/api/discover_status` 渐进展示(verifying → alive/dead)。
- **可信度分层** — official(目标地区官方)/ authority(行业权威)/ local(本地媒体)/ self(自媒体)。
- **苹果官网风格前端** — React 19 + Tailwind v4 + Motion,整屏滚动 + 电影感 reveal,品牌色 Viridian 铬绿单色点缀。

---

## 技术栈

| 层 | 技术 |
|----|------|
| 后端 | Python 标准库(`http.server`)+ SQLite,零 Web 框架依赖 |
| LLM | DeepSeek(摘要 / 需求分析 / 信源分层,function calling)|
| 向量 | bge-m3 via SiliconFlow(回退 Ollama 本地嵌入)|
| 搜索 | Tavily Search API(海外原生)|
| 前端 | React 19 + Vite + Tailwind v4 + Motion + react-router 7 + @phosphor-icons |

---

## 目录结构

```
intel-engine/
├── web.py          # HTTP 服务:托管前端 dist + /api/*(latest/analyze/discover/discover_status)
├── backends.py     # LLM 后端:DeepSeek 对话/工具调用、SiliconFlow 嵌入、Ollama 回退
│                   #   + plan_sources / classify_sources / analyze_demand
├── discover.py     # AI 全网信源发现:Tavily 搜索 + 国家码硬信号 + LLM 分层 + 探活
├── poller.py       # 抓取轮询(http_get:TLS 容错抓取)
├── pipeline.py     # 订阅落地:populate_sub(发现信源 → 抓取 → 入库)
├── crawl.py        # 抓取
├── sources.py      # 信源定义
├── channels.py     # 渠道
├── ingest.py       # 入库
├── summarize.py    # 摘要
├── analysis.py     # 分析
├── engine.py       # 引擎
├── run.py          # 调度入口(poller 实时线)
├── docs/           # 功能流程图、前端设计、原型
└── frontend/       # React 前端(独立构建,产物 dist/)
```

> 运行时数据(`*.db`、`emb_cache.json`、`outbox*/`)与密钥(`.env`)均已 gitignore,不入仓。

---

## 本地运行

### 1. 配置密钥

```bash
cp .env.example .env   # 填入 DEEPSEEK / SILICONFLOW / TAVILY key
```

### 2. 后端

```bash
python3 web.py 8787        # 启 API + 前端托管(开发端口 8787)
python3 run.py loop        # (可选)启 poller 实时监测线
python3 discover.py 出口小商品到中东   # 单测信源发现
```

### 3. 前端

```bash
cd frontend
npm install
npm run dev                # http://localhost:5280,/api 代理到 :8787
npm run build              # 产物 frontend/dist/
```

---

## 部署架构(生产)

```
用户 ──HTTPS──> https://intel.yisuitec.com   (CDN → OSS 桶 intel-engine-web,React 静态站)
用户 ──HTTPS──> https://intel-api.yisuitec.com (CDN → VPS 47.77.231.76:80,后端 API,缓存 TTL=0)
```

- **后端**:VPS(阿里云海外香港 `47.77.231.76`),`web.py` 跑在 `:80`,`.env` 同目录。经 `intel-api.yisuitec.com` CDN 域名以 HTTPS 对外(CDN 回源 HTTP,边缘终止 TLS,关缓存以保证 `/api/discover*` 实时)。
- **后端更新流程**(git pull,非 scp):本地改完 `git push` → VPS 上 `cd /root/intel-engine && bash deploy.sh`(拉取 + 安全重启 web.py)。VPS 用只读 deploy key 认证;`.env`/`*.db` 为本地 untracked,`git pull` 不会触碰。
- **前端**:`npm run build`(`.env.production` 注入 `VITE_API_BASE=https://intel-api.yisuitec.com`)→ 产物同步到 OSS 桶 `intel-engine-web`(cn-hangzhou,静态托管 + ErrorDocument=index.html HttpStatus=200 兜底 SPA 路由)→ `intel.yisuitec.com` CDN 回源该桶。
  ```bash
  cd frontend && npm run build
  aliyun oss sync dist/ oss://intel-engine-web/ --endpoint=oss-cn-hangzhou.aliyuncs.com -f
  ```
- **证书**:`intel`/`intel-api` 共用一张 Let's Encrypt 多 SAN 证书(在 VPS 用 acme.sh 手动 DNS 模式签发,DNS TXT 经 alidns 添加),上传绑定到两个 CDN 域名。**90 天到期,需手动续签**(manual 模式不自动续)。
- 旧入口 `http://47.77.231.76/`(web.py 直接托管 dist)仍可用作直连兜底。

---

## 约束

- 仅采集**公开 / 非个人**数据,拒绝违反 PIPL 的抓取。
- 数据清理用 `DELETE FROM`,不直接删库文件。
