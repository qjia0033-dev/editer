# 系统架构

业务背景见 [business-context.md](business-context.md)。这份文档讲代码怎么分层、一篇稿子怎么走完全程、每一步出错会怎样。

## 一张图

```mermaid
flowchart LR
    subgraph 工作台["工作台（React · frontend/）"]
        UI1[编辑部流程]
        UI2[文章库 / 新闻源 / 风格库]
        UI3[审核发布]
    end

    subgraph 后端["后端（FastAPI · backend/app/）"]
        AUTH[auth.py 登录 / 角色 / 审计] --> R[routers/ 接口]
        R --> WF[agents/ LangGraph 工作流]
        R --> S[services/ 业务逻辑]
        WF --> S
        S --> LLM[llm/ 模型 Provider]
        S --> RET[retrieval/ 检索引擎]
        S --> ST[(data/ JSON：文章 / 草稿 / 风格库)]
        S --> PUB[publishers/website.py]
        WF --> DB[(编辑部数据库：运行记录 / 检查点 / 审计 / 账号)]
        AUTH --> DB
    end

    RSS[(RSS 新闻源)] --> R
    工作台 -->|nginx 或 Vite 代理| AUTH
    LLM --> M[(DeepSeek / Kimi / OpenAI 兼容接口)]
    PUB --> WP[(WordPress REST API)]
```

编辑部数据库：本机是 SQLite 文件，Docker Compose 部署时是 PostgreSQL（`backend/app/db.py`，表结构一样）。

## 分层

| 层 | 位置 | 管什么 |
|---|---|---|
| 工作台 | `frontend/src/pages/` | `Pipeline.jsx` 编辑部流程（概览、从文章库选或粘贴来稿开始、流程图、原文和稿子对照、证据、拍板、重试），`Rewrite.jsx` AI Rewrite（编辑手边的工具：文章改写、人话改写、翻译打散、自研检测），`Library.jsx` 看文章、开始流程，`Sources.jsx` 管新闻源，`Voice.jsx` 管风格库（House Style），`Review.jsx` 审核和导出，`Settings.jsx` 换模型、看用量。界面默认英文，可切中文 |
| 登录和权限 | `backend/app/auth.py` | 中间件：登录、按角色放行、写审计日志 |
| 接口 | `backend/app/routers/` | 只收参数、调业务、回结果。请求和响应都有 Pydantic 模型（`backend/app/schemas/`） |
| 工作流 | `backend/app/agents/` | LangGraph 状态图：把各个业务步骤串起来，管重试、人工节点、断点恢复 |
| 业务 | `backend/app/services/` | 采集、改写、审核、导出的具体逻辑 |
| 模型 | `backend/app/llm/` | 所有模型调用的唯一入口 |
| 检索 | `backend/app/retrieval/` | 查重和找风格样例共用的检索引擎 |
| 存储 | `backend/app/db.py`；`vectordb.py`、`style_store.py`、`draft_store.py` 等 | 编辑部数据库；文章库、风格库、草稿库（JSON 文件） |
| 发布 | `backend/app/publishers/website.py`、`review_gate.py` | 发到 WordPress；发布前的审核关卡和防重复 |

`backend/app/main.py` 只做组装：挂中间件、挂路由、托管前端构建产物，启动时把上次没跑完的流程标成「被打断」。共享对象（各个库、任务管理器）在 `backend/app/state.py` 里，整个进程只建一次。

仓库里还有多平台文案、AI 检测这些「人话」的功能（`matrix`、`detector`、`humanize`），不在 BMI 流水线上，工作台导航里也不显示，这里不讲。

## 工作流（LangGraph）

代码：`backend/app/agents/editorial_graph.py`（图和节点）、`runs.py`（开始、拍板、重试、停止）、`events.py`（节点事件）。

一次运行 = 一篇文章走一遍状态图。LangGraph 的 `thread_id` 就是运行 id。下面这张图是 LangGraph 根据代码自己画的（`GET /workflow/graph`），虚线是条件分支：

```mermaid
graph TD;
	__start__([start]):::first
	load_article(load_article)
	check_duplicates(check_duplicates)
	duplicate_gate(duplicate_gate)
	retrieve_style(retrieve_style)
	generate(generate)
	validate(validate)
	detect_ai_tone(detect_ai_tone)
	humanize(humanize)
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
	validate --> detect_ai_tone;
	detect_ai_tone -.-> humanize;
	detect_ai_tone -.-> human_review;
	humanize --> human_review;
	publish --> __end__;
```

### 每个节点

| 节点 | 做什么 | 调用的代码 | 出错时 |
|---|---|---|---|
| `load_article` 读文章 | 取文章，记标题和正文长度 | `vectordb.get_article` | 文章不存在：停下等人 |
| `check_duplicates` 查重 | 读采集时标出的疑似重复（`possible_duplicate_of`） | 标记来自 `retrieval/dedup.py` | — |
| `duplicate_gate` 重复确认（人） | 有疑似重复才走到这里。停下问编辑：继续写还是不写了 | `interrupt()` | 选「不写了」直接结束，不花模型费用 |
| `retrieve_style` 找风格样例 | 用原文去风格库检索范文，算置信度 | `services/style._resolve_style` | 检索为空：照常改写，审核时提示 |
| `generate` 改写 | 调模型改写，生成草稿进审核队列。默认写英文稿；目标篇幅是原文的 0.6–1.15 倍 | `services/rewrite._perform_single_rewrite` | 临时故障自动重试；结构校验两次都不过：停下等人。见下文 |
| `validate` 核对 | 整理审核要看的信号：疑似重复、风格样例不够像、原文数字没写进稿子、没有事实锚点 | 读草稿的质量字段 | — |
| `detect_ai_tone` AI 腔检测 | 用自研检测给稿子打 AI 腔分（纯规则，不调模型、不花钱）；分数达到阈值（默认 32，`WORKFLOW_HUMANIZE_AT`）就走去 AI 腔 | `self_detector.scan` | — |
| `humanize` 去 AI 腔 | 只在分数够高（或开始时选了「总是做」）才走到这里。跑人话改写管线，出另一版；再拿原文做一次数字核对，多出数字就整版丢掉 | `services/humanize._perform_humanize` | 临时故障自动重试；其他失败不卡流程，模型初稿照常进审核，审核时提示 |
| `human_review` 人工审核 | 停下等审稿人通过或退回，写进草稿库和编辑日志。有去 AI 腔版时二选一；选了去 AI 腔版，先把草稿正文换掉（草稿库记一次编辑历史）再通过 | `interrupt()`、`draft_store` | — |
| `publish` 发布 | 开始流程时选了「自动发到官网」才走到这里 | `routers/publish.publish_to_platform` | 临时故障自动重试；其他错误停下等人 |

所有稿子都要经过人工审核，没有自动通过这条路。`validate` 只决定审核时提示什么。

**篇幅为什么跟着原文走**：改写指令要求保留原文每一个事实。原来用固定区间（比如 250–450 词），遇到 639 词的原文，模型要么删事实、要么超长，结构校验必然失败。2026-11-13 第一次用真实模型试跑就碰到了这种情况，所以改成按原文长度定（`editorial_graph._target_length`）。

**来稿入口**：除了文章库（新闻源采集来的），流程页还能直接粘贴来稿（新闻稿、邮件来稿），先建成一篇已确认的文章，再走同一条流程。对应 BMI 的问题：编辑把稿子贴进公网 ChatGPT。

**去 AI 腔为什么默认按分数触发**：人话改写一篇要多调约 4 次模型、多等约 25 秒。真实模型跑 30 篇，新闻稿的 AI 腔分都在 0–4，自动模式一次也没触发（见评测报告第二节）。开始流程时可以选「总是做」或「不做」。

**中英双语**：每条节点事件、审核提示、报错都同时存中文和英文（`message` / `message_en`），工作台按界面语言显示。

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
| 模型 Provider | 请求没成功：限流（429）、连不上 | `llm/openai_compat.py` | 最多 3 次，退避；超时和 5xx 默认不重发，因为请求可能已经被处理并计费 |
| 改写校验 | 请求成功了，内容不合格：不是 JSON、缺字段、写成摘要、多出原文没有的数字 | `services/rewrite._rewrite_with_api` | 把原因发回模型重做 1 次 |
| 工作流节点 | 这一步遇到临时故障：模型超时、连不上、平台暂时不可用 | LangGraph `RetryPolicy`（`generate`、`publish`） | 一共试 3 次，间隔 2 秒起翻倍（`WORKFLOW_MAX_ATTEMPTS`、`WORKFLOW_RETRY_INTERVAL`） |

只有临时故障会被节点重试。结构校验失败、文章不存在、WordPress 账号没配这类错误重试没用，直接停下等人。

### 断点恢复

- 每走完一个节点，LangGraph 都把整个状态写进检查点（SQLite 用 `SqliteSaver`，PostgreSQL 用 `PostgresSaver`）。
- 某一步失败：运行停在这一步。人点「从断点重试」，就从最后一个检查点接着跑，前面做完的节点不重做。
- 人工节点用 `interrupt()` 停下，拍板后用 `Command(resume=...)` 接着跑。人工节点在 `interrupt()` 之前不做任何写操作，因为恢复时这个节点会从头再跑一遍。
- 服务重启：启动时把 `running` 的运行标成 `interrupted`。检查点还在，点重试照样接着跑。
- 不会重复花钱：改写前先看这篇文章有没有草稿，有就直接接着用。不会重复发布：见下文「审核关卡」。

### 每次运行花了多少

模型的每次调用都记下是哪次运行发起的（`run_id`，日志里也带），所以每条运行都能算出：模型调用次数、Token、模型耗时、估算费用、从开始到进审核队列的时间、自动重试次数（`runs.run_metrics`）。工作台顶部的概览（`GET /workflow/stats`）汇总所有运行：平均到审核时间、第一次输出就通过校验的比例、自动重试次数、总费用。

费用按 `backend/app/pricing.py` 的单价估算：默认是 DeepSeek `deepseek-flash` 的高峰价（2026-11-13 从官方价格页读取；当天 `deepseek-chat` 实际由 deepseek-flash 回答）。缓存命中的输入 Token 按命中价算。非高峰时段半价，所以按这个单价算出来的是上限。价格变了改 `.env` 里的 `MODEL_PRICE_*`。

### 故障注入

`WORKFLOW_FAULTS=on` 时，开始流程可以带 `faults` 参数，在真实代码路径上制造故障：模型超时、模型乱回、检索为空、发布失败（`backend/app/faults.py`）。工作台「编辑部流程」页会多出一个「演示：制造一个故障」选项。默认关闭。测试结果见 [evaluation-report.md](evaluation-report.md)。

## 模型层

- 业务代码只调 `llm.get_provider().chat(messages)`，不认识具体厂商。
- 换模型只改 `backend/.env`：`LLM_PROVIDER=deepseek`（默认）、`moonshot`，或 `openai_compat` 加自定义地址。设置页改了也立即生效。
- 错误分五类（`backend/app/llm/errors.py`）：超时、限流、鉴权失败、返回格式不对、服务不可用。每类带一句给编辑看的中文提示。
- 每次调用记模型、Token 数、耗时，存进用量统计（`usage_store.py`）。

## 检索层

查重和找风格样例用同一个引擎（`backend/app/retrieval/engine.py`），用 `RETRIEVAL_MODE` 切换：

| 模式 | 怎么算 |
|---|---|
| `hash`（默认） | 词的哈希向量 + 余弦相似度，不需要下载模型 |
| `bm25` | 关键词打分 |
| `dense` | 多语向量模型（默认 `paraphrase-multilingual-MiniLM-L12-v2`，中英马来文都能用） |
| `hybrid` | BM25 和向量两路合并 |

另外可以打开重排（`RERANK=on`，默认 `bge-reranker-base`）。模型只用本机已下载的，服务运行时不联网下模型。

查重分两层：先按文章 id（由 guid / url 算出）精确去重；再算内容和标题相似度，像的就记进 `possible_duplicate_of`，带上分数和方法。只打标记，不丢文章，是不是重复由编辑在 `duplicate_gate` 判断。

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

- 除健康检查、登录、前端静态文件和「发到手机」页，每个接口都要带 `Authorization: Bearer <token>`。token 由 `POST /auth/login` 换，默认 12 小时过期。
- 三种角色，高的包含低的：`editor` 编辑、`reviewer` 审稿人（审核、发布、导出）、`admin` 管理员（设置、发布账号、账号、审计日志）。规则在 `auth.RULES` 里按路径配；流程里的审核拍板在路由里按 `decision` 判断。
- 每个写操作记一条审计：谁、什么角色、方法 + 路径、结果码、请求 ID。不记请求内容。登录成功和失败也记。

## 部署

`docker-compose.yml` 起三个服务：`db`（PostgreSQL 16）→ `api`（本仓库 `Dockerfile` 的 `api` 目标，非 root 运行）→ `web`（nginx 托管工作台，找不到静态文件的请求转给 `api`）。数据库不对外开端口；工作台默认只对本机开放。详见 [deployment-guide.md](deployment-guide.md)。

## 日志和追踪

- 每个请求有一个请求 ID（响应头 `X-Request-ID`）。后台任务和工作流沿用创建它的那个请求的 ID。
- 日志是结构化 JSON，级别用 `LOG_LEVEL` 控制。工作流每个节点事件也打一行日志，带 `run_id` 和节点名。
- 模型返回的错误文本里如果带了 key，打码后才进日志。

## 安全边界

- 密钥只放 `backend/.env`，不进仓库、不进镜像（`.dockerignore`）、不进日志、不进任务文件。
- 本机模式下只有本机能调接口；局域网设备只能打开「发到手机」的单篇页面（`security.py`）。
- WordPress 地址只放行 https，而且必须解析到公网 IP；发请求前再查一次，不跟随跳转。
- 故障注入默认关闭，开了也只影响带 `faults` 参数的那条运行。

## 现在还没有的

- **文章、草稿、风格库还在 JSON 文件里**：放进数据库的是工作流状态、检查点、审计和账号。多个 `api` 实例同时跑会互相覆盖 JSON 文件，现在只能跑一个实例。
- **工作台没有账号管理页**：账号用 `python -m app.cli` 管。
- **没有接专门的链路追踪工具**：每条运行的节点事件、模型调用、Token、耗时、费用都有记录，工作台能看，但没有接 LangSmith / Phoenix 这类工具，也没有按天的趋势图。
- **没有做安全测试**：Prompt Injection、恶意 URL、超长文本这些还没系统地测过。
