# 系统架构

RSS 来稿先进入文章库。编辑挑一篇，确认写作风格和要求，再生成初稿。

[看来源](https://qjia0033-dev.github.io/newsroom-ai-portfolio/demo/#sources) · [试改写](https://qjia0033-dev.github.io/newsroom-ai-portfolio/demo/#write) · [核对原文](https://qjia0033-dev.github.io/newsroom-ai-portfolio/demo/#source)

## 一张图

```mermaid
flowchart TD
    S["RSS 订阅源"] --> A["文章库"]
    S --> B["来源默认风格和写作要求"]
    A --> C["编辑选稿"]
    C --> D["确认本篇风格和要求"]
    B --> D
    D --> E{"疑似重复？"}
    E -->|否| F["检索写作参考"]
    E -->|是| G["编辑判断"]
    G -->|继续| F
    G -->|重复| H["结束"]
    F --> I["生成初稿并核对数字"]
    I --> J["人工审核"]
    J -->|通过| K["导出或按设置发布"]
    J -->|退回| L["修改稿件"]
```

### 来源怎么绑定写法

1. [来源管理](../../frontend/src/pages/Sources.jsx)接入 RSS。采集服务逐个来源记录成功、失败和新增篇数，先按文章编号排重，再标记相似报道。
2. 编辑在「风格库」导入范文。在「来源管理」给订阅源绑定默认风格库和写作要求。采集和预览不触发改写。[选稿测试](../../backend/tests/test_before_rewrite.py)
3. 编辑在「改写台」决定本篇是否沿用来源设置。比如同一来源通常写商业快讯，某一篇可以改用业绩报道的写法，要求先写当季营收。
4. [工作流](../../backend/app/agents/editorial_graph.py)按所选库检索写作参考，把写作要求、原文和参考材料分开交给[改写服务](../../backend/app/services/rewrite.py)。数字回到原稿核对，最后由审稿人决定是否签发。

| 操作 | 接口与参数 |
| --- | --- |
| 查看来源设置 | `GET /sources` |
| 保存默认值 | `PUT /sources/style`，传 `source`、`style_library` 和 `instruction`。后两项都设为 `null` 可清除绑定 |
| 沿用来源设置 | `POST /workflow/runs` 提交来稿编号。省略风格库和写作要求时继承 RSS 来源配置。粘贴和外部导入的稿件不继承 RSS 设置 |
| 单篇更换风格 | `style_library` 指定另一个风格库。显式传 `null` 改用跨库匹配。`use_style: false` 关闭范文参考 |
| 单篇更换要求 | `instruction` 传新要求，最多 2,000 个字符。显式传 `null` 清除本篇要求。单篇修改不写回来源 |

单篇更换风格（含跨库匹配和关闭范文参考）时，不自动带入来源的默认要求。只改写作要求仍可保留来源的风格库。工作流启动时保存本篇的选择，暂停期间修改来源设置只影响后续新流程。[风格绑定测试](../../backend/tests/test_source_style.py)

[来源接口](../../backend/app/routers/sources.py) · [工作流接口](../../backend/app/routers/workflow.py) · [风格检索](../../backend/app/services/style.py)

## 分层

| 层 | 位置 | 作用 |
| --- | --- | --- |
| React 工作台 | [页面](../../frontend/src/pages/) | 接入来源、导入范文、配置改写、核对初稿、签发和导出 |
| 登录与权限 | [auth.py](../../backend/app/auth.py) | 按角色放行，记录审计日志 |
| FastAPI 接口 | [路由](../../backend/app/routers/)和[数据结构](../../backend/app/schemas/) | 校验请求，调用业务服务，返回结果 |
| LangGraph 工作流 | [节点与运行管理](../../backend/app/agents/) | 条件分支、重试、人工确认与断点恢复 |
| 业务逻辑 | [服务](../../backend/app/services/) | 采集、改写、审核和导出 |
| 检索 | [检索引擎](../../backend/app/retrieval/) | 标记重复来稿、挑选写作参考 |
| 模型 | [模型接口](../../backend/app/llm/) | 转发模型请求，处理超时和用量记录 |
| 存储 | [数据库](../../backend/app/db.py)与[共享对象](../../backend/app/state.py) | SQLite 或 PostgreSQL 保存工作流状态。JSON 文件保存文章、草稿和范文 |
| 发布 | [审核检查](../../backend/app/review_gate.py)与[WordPress](../../backend/app/publishers/website.py) | 核对审核状态和既有发布记录，再发送内容 |

[服务入口](../../backend/app/main.py)加载中间件与路由，启动时把上次未完成的运行标为「被打断」。

### 审稿台的数据来源

正式版从 `GET /workflow/queue` 读取所有未结束的流程和最近 50 条记录。审核列表按草稿查找所属流程。流程仍在运行、等待处理或暂停时，需要回审稿台处理，独立审批接口会拒绝该稿件的审批请求。

草稿详情和保存接口返回 `current_check`。每次保存或撤销后，服务端重新核对当前标题和正文，分开返回新增数字，合并计算遗漏项。原文不可用时返回 `available: false`。初稿检查保留在流程详情里。数值按十进制精确换算，百分数与百分点沿用同一分组，时间、单位和对象仍需人工核对。

工程版在保存、通过和退回时用 `expected_revision` 指明读稿时的 `edit_count`。内容改变时计数递增，撤销也算新版本。版本不同返回 HTTP 409。旧客户端省略版本时，服务端只能从收到请求开始保护异步流程，无法判断用户读稿后是否发生过修改。

审核决定经 `POST /workflow/runs/{run_id}/decision` 送入 LangGraph。写入时再核对一次版本，冲突就重新等待人工确认。发布前检查审核记录里的版本与待发布内容是否一致。版本不符需停止旧流程并重新审核。草稿库使用 JSON 文件与进程内锁，应用应使用单个服务进程。

演示版在 `frontend` 目录运行 `npm run build:demo` 单独构建。Vite 把来源管理、风格库、改写台、设置与接口模块切换到 `frontend/src/demo/`。浏览器用[本地哈希向量](../../frontend/src/demo/StyleMatch.js)匹配范文，从[示例段落](../../frontend/src/demo/StyleBook.js)组合改写预览。页面内的绑定和修改在刷新时重置。

## 工作流（LangGraph）

代码：`backend/app/agents/editorial_graph.py`（图和节点）、`runs.py`（开始、拍板、重试、停止）、`events.py`（节点事件）。

一次运行 = 一篇文章走一遍状态图。LangGraph 的 `thread_id` 就是运行 id。图中列出编辑部的主要步骤，虚线表示条件分支。运行中的服务可通过 `GET /workflow/graph` 返回完整状态图。

```mermaid
graph TD;
	__start__([start]):::first
	load_article(load_article)
	check_duplicates(check_duplicates)
	duplicate_gate(duplicate_gate)
	retrieve_style(retrieve_style)
	generate(generate)
	validate(validate)
	human_review(human_review)
	publish(publish)
	__end__([end]):::last
	__start__ --> load_article;
	check_duplicates -.-> duplicate_gate;
	check_duplicates -.-> retrieve_style;
	duplicate_gate -.-> __end__;
	duplicate_gate -.-> retrieve_style;
	generate --> validate;
	human_review -.-> __end__;
	human_review -.-> publish;
	load_article --> check_duplicates;
	retrieve_style --> generate;
	validate --> human_review;
	publish --> __end__;
```

### 每个节点

| 节点 | 做什么 | 调用的代码 | 出错时 |
|---|---|---|---|
| `load_article` 读文章 | 取文章，记标题和正文长度 | `vectordb.get_article` | 文章不存在：停下等人 |
| `check_duplicates` 查重 | 读采集时标出的疑似重复（`possible_duplicate_of`） | 标记来自 `retrieval/dedup.py` | — |
| `duplicate_gate` 重复确认（人） | 有疑似重复才走到这里。停下问编辑：继续写还是不写了 | `interrupt()` | 选「不写了」直接结束，不花模型费用 |
| `retrieve_style` 找风格样例 | 按本篇设置检索范文，计算匹配分数 | `services/style._resolve_style` | 检索为空：照常改写，审核时提示 |
| `generate` 改写 | 调模型改写，生成草稿进审核队列。默认写中文稿，可选英文。同语种稿件按原文长度调整目标篇幅 | `services/rewrite._perform_single_rewrite` | 临时故障自动重试。结构校验两次都不过：停下等人。见下文 |
| `validate` 核对 | 整理审核要看的信号：疑似重复、风格样例不够像、原文数字没写进稿子、没有事实锚点 | 读草稿的质量字段 | — |
| `human_review` 人工审核 | 等待审稿人批准或退回，将结果写入草稿库和编辑日志 | `interrupt()`、`draft_store` | — |
| `publish` 发布 | 选择「发到 WordPress」且审核通过后才进入 | `routers/publish.publish_to_platform` | 临时故障自动重试。其他错误停下等人 |

`validate` 生成审核提示。`human_review` 等待审稿人作决定。

同语种改写时，`_target_length` 按原文的 0.6–1.15 倍计算目标区间，并为短稿设置下限。中文按字符、英文按词计数，中英互译走自动篇幅。

粘贴的新闻稿或邮件会先保存为已确认来稿，再走同一条工作流。

节点事件用 `message` 和 `message_en` 保存中英文消息，工作台按界面语言显示。

### 文章和草稿的状态

文章：`new`（刚采进来）→ `saved`（编辑确认要用）。只有 `saved` 的文章能开始流程。

草稿：`draft`（送审中）→ `approved` / `rejected` → `published`（导出过）。发到 WordPress 的记录追加在草稿的 `published_to` 里。

### 运行状态

| 状态 | 意思 | 能做什么 |
|---|---|---|
| `running` | 正在跑 | 等 |
| `waiting_duplicate` | 停在重复确认 | 继续 / 不写了 |
| `waiting_review` | 停在人工审核 | 通过 / 退回（要审稿人） |
| `failed` | 某一步失败，停在这一步 | 从断点重试 / 停止 |
| `interrupted` | 服务重启时正在跑 | 从断点重试 / 停止 |
| `stopped` / `dropped` / `rejected` / `approved` / `published` | 结束 | — |

两个人同时点同一个按钮，只有一个生效：状态切换用一条带条件的 `UPDATE`。同一篇文章同时只能有一条没走完的流程。

### 三层重试

| 层 | 管什么 | 在哪 | 默认 |
|---|---|---|---|
| 模型 Provider | 请求没成功：限流（429）、连不上 | `llm/openai_compat.py` | 最多 3 次，退避。超时和 5xx 默认不重发，因为请求可能已经被处理并计费 |
| 改写校验 | 请求成功了，内容不合格：不是 JSON、缺字段、写成摘要、多出原文没有的数字 | `services/rewrite._rewrite_with_api` | 把原因发回模型重做 1 次 |
| 工作流节点 | 这一步遇到临时故障：模型超时、连不上、平台暂时不可用 | LangGraph `RetryPolicy`（`generate`、`publish`） | 一共试 3 次，间隔 2 秒起翻倍（`WORKFLOW_MAX_ATTEMPTS`、`WORKFLOW_RETRY_INTERVAL`） |

只有临时故障会被节点重试。结构校验失败、文章不存在、WordPress 账号没配这类错误重试没用，直接停下等人。

### 断点恢复

- 每走完一个节点，LangGraph 都把整个状态写进检查点（SQLite 用 `SqliteSaver`，PostgreSQL 用 `PostgresSaver`）。
- 某一步失败：运行停在这一步。人点「从断点重试」，就从最后一个检查点接着跑，前面做完的节点不重做。
- 人工节点用 `interrupt()` 停下，拍板后用 `Command(resume=...)` 接着跑。人工节点在 `interrupt()` 之前不做任何写操作，因为恢复时这个节点会从头再跑一遍。
- 服务重启：启动时把 `running` 的运行标成 `interrupted`。检查点还在，点重试照样接着跑。
- 恢复改写前先查已有草稿。已生成且仍在待审的草稿直接复用，避免再次生成。

### 每次运行花了多少

`runs.run_metrics` 按 `run_id` 记录模型调用次数、Token、耗时、估算费用、送审用时和自动重试次数。`GET /workflow/stats` 提供「流程概览」。首次送审指第一份返回的初稿通过校验并进入审核队列，超时请求单独记录。

费用按 `backend/app/pricing.py` 的单价估算：默认是 DeepSeek `deepseek-flash` 的高峰价（2026-11-13 从官方价格页读取。当天 `deepseek-chat` 实际由 deepseek-flash 回答）。缓存命中的输入 Token 按命中价算。非高峰时段半价，所以按这个单价算出来的是上限。价格变了改 `.env` 里的 `MODEL_PRICE_*`。

### 故障注入

`WORKFLOW_FAULTS=on` 时，开始流程可以带 `faults` 参数，在真实代码路径上制造故障：模型超时、模型乱回、检索为空、发布失败（`backend/app/faults.py`）。改写台会多出一个「演示：制造一个故障」选项。默认关闭。测试结果见 [evaluation-report.md](evaluation-report.md)。

## 模型层

- 业务代码只调 `llm.get_provider().chat(messages)`，不认识具体厂商。
- 换模型只改 `backend/.env`：`LLM_PROVIDER=deepseek`（默认）、`moonshot`，或 `openai_compat` 加自定义地址。设置页改了也立即生效。
- 错误分五类（`backend/app/llm/errors.py`）：超时、限流、鉴权失败、返回格式不对、服务不可用。每类带一句给编辑看的中文提示。
- 每次调用记模型、Token 数、耗时，存进用量统计（`usage_store.py`）。

## 检索层

[风格检索](../../backend/app/services/style.py)先限定风格库，再按相似程度排序。匹配分达到阈值时附上范文片段，匹配偏低时只参考库里的句长、段落节奏和语气等特征。工作流默认最多取 3 篇，阈值 0.18。没有合适的样例时会提醒编辑核对写法。

查重和找风格样例用同一个引擎（`backend/app/retrieval/engine.py`），用 `RETRIEVAL_MODE` 切换：

| 模式 | 怎么算 |
|---|---|
| `hash`（默认） | 词的哈希向量 + 余弦相似度，不需要下载模型 |
| `bm25` | 关键词打分 |
| `dense` | 多语向量模型（默认 `paraphrase-multilingual-MiniLM-L12-v2`，中英马来文都能用） |
| `hybrid` | BM25 和向量两路合并 |

另外可以打开重排（`RERANK=on`，默认 `bge-reranker-base`）。模型只用本机已下载的，服务运行时不联网下模型。

查重分两层：先按文章 id（由 guid / url 算出）精确去重。再算内容和标题相似度，像的就记进 `possible_duplicate_of`，带上分数和方法。只打标记，不丢文章，是不是重复由编辑在 `duplicate_gate` 判断。

每次检索都会往 `data/retrieval_log.jsonl` 写一行：查询、模式、前 50 个候选和分数、最终交出去的结果。查询里的密钥先打码再写。

哪种模式最好，由 `evaluation/` 里的评测决定，见 `evaluation/README.md`。

## 审核关卡

`backend/app/review_gate.py`，`POST /publish` 和工作流的 `publish` 节点走的是同一段代码：

- `PUBLISH_REQUIRE_REVIEW` 里的平台（默认 `website` = WordPress）只能发草稿库里的稿子，不能贴一段文字直接发。
- 带了 `draft_id`，这篇草稿就必须已经审核通过。
- 同一篇草稿、同一个平台、同一种发布方式只发一次：再发直接返回上次的结果（`duplicate: true`），不再调平台接口。检查和发布在同一把锁里，两个请求同时到也只发一次。
- 导出 CSV / JSON（`/drafts/{id}/publish`）同样要求审核通过。

## 存储

### 编辑部数据库（`backend/app/db.py`）

没设 `DATABASE_URL` 时是 SQLite 文件（`EDITORIAL_DB_PATH`，默认 `data/editorial.sqlite3`），设了 `postgresql://...` 就是 PostgreSQL。启动时按需建表。

| 表 | 存什么 |
|---|---|
| `workflow_runs` | 每次运行：文章、状态、停在哪一步、谁开始的、错误原因 |
| `workflow_events` | 每一步的事件：开始、重试、出错、提醒、拍板、完成 |
| `checkpoints` 等 | LangGraph 检查点（表由 LangGraph 自己建） |
| `audit_log` | 审计日志 |
| `users` / `sessions` | 账号（scrypt 加盐哈希）和登录会话（只存 token 的 SHA-256） |

### JSON 文件（`backend/data/`）

先写临时文件再改名，不会写出半截文件。

| 文件 | 存什么 |
|---|---|
| `store.json` | 采来的文章、确认状态 |
| `style_store.json` | 风格库范文和向量 |
| `draft_store.json` | 草稿、审核记录、发布记录 |
| `job_store.json` | 后台任务状态 |
| `usage_store.json` | 模型用量 |
| `edit_log.jsonl` | 编辑的修改和审核操作 |

代码里还留着 Pinecone 后端（`VECTOR_BACKEND=pinecone`），这是作业原型用的。新的检索引擎和语义查重只接在本地后端上。

## 登录、角色和审计

`backend/app/auth.py`。`AUTH_MODE=off`（本机默认）不用登录，所有请求都当成本机管理员 `local`。`AUTH_MODE=on`（Docker Compose）时：

- 除健康检查、登录相关的公开接口和前端静态文件，每个接口都要带 `Authorization: Bearer <token>`。token 由 `POST /auth/login` 换，默认 12 小时过期。
- 三种角色，高的包含低的：`editor` 编辑、`reviewer` 审稿人（审核、发布、导出）、`admin` 管理员（设置、发布账号、账号、审计日志）。规则在 `auth.RULES` 里按路径配。流程里的审核拍板在路由里按 `decision` 判断。
- 每个写操作记一条审计：谁、什么角色、方法 + 路径、结果码、请求 ID。不记请求内容。登录成功和失败也记。

## 部署

`docker-compose.yml` 起三个服务：`db`（PostgreSQL 16）→ `api`（本仓库 `Dockerfile` 的 `api` 目标，非 root 运行）→ `web`（nginx 托管工作台，找不到静态文件的请求转给 `api`）。数据库不对外开端口。工作台默认只对本机开放。详见 [deployment-guide.md](deployment-guide.md)。

## 日志和追踪

- 每个请求有一个请求 ID（响应头 `X-Request-ID`）。后台任务和工作流沿用创建它的那个请求的 ID。
- 日志是结构化 JSON，级别用 `LOG_LEVEL` 控制。工作流每个节点事件也打一行日志，带 `run_id` 和节点名。
- 模型返回的错误文本里如果带了 key，打码后才进日志。

## 安全边界

- 本机的模型密钥由环境变量或 `backend/.env` 提供。WordPress 账号另存于 `backend/data/publish_accounts.json`，由[账号存储模块](../../backend/app/publish_accounts.py)限制文件权限并遮挡密钥。配置、数据和备份需分开保管。
- 本机开发环境默认只接受来自本机的请求（`security.py`）。
- WordPress 地址只放行 https，而且必须解析到公网 IP。发请求前再查一次，不跟随跳转。
- 故障注入默认关闭，开了也只影响带 `faults` 参数的那条运行。

## 运行边界

- **单实例**。文章、草稿和风格库使用本地 JSON 文件和进程内锁。多实例部署需要先解决共享存储与并发写入。
- **账号**。[命令行工具](../../backend/app/cli.py)管理账号。登录、审核和审计分角色执行。
- **排查故障**。按请求编号和运行编号串起节点、模型调用和费用记录。[本机部署与排错](deployment-guide.md)

[项目背景](business-context.md) · [复测数据](evaluation-report.md) · [返回项目](../../README.md)
