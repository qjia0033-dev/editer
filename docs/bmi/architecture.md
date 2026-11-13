# 系统架构

业务背景见 [business-context.md](business-context.md)。这份文档讲代码怎么分层、一篇稿子怎么走完全程、每一步出错会怎样。

## 一张图

```mermaid
flowchart LR
    subgraph 工作台["工作台（React · frontend/）"]
        UI1[新闻源 / 选文]
        UI2[改写]
        UI3[审核]
    end

    subgraph 后端["后端（FastAPI · backend/app/）"]
        R[routers/ 接口] --> S[services/ 业务逻辑]
        S --> LLM[llm/ 模型 Provider]
        S --> RET[retrieval/ 检索引擎]
        S --> ST[(data/ JSON 存储)]
        S --> PUB[publishers/website.py]
        J[jobs.py 后台任务] --> S
    end

    RSS[(RSS 新闻源)] --> R
    工作台 --> R
    LLM --> M[(DeepSeek / Kimi / OpenAI 兼容接口)]
    PUB --> WP[(WordPress REST API)]
```

## 分层

| 层 | 位置 | 管什么 |
|---|---|---|
| 工作台 | `frontend/src/pages/` | 编辑用的界面。`Sources.jsx` 管新闻源，`Library.jsx` 看文章、确认选文，`Workbench.jsx` 改写和送审，`Voice.jsx` 管风格库，`Review.jsx` 审核和导出，`Settings.jsx` 换模型、看用量 |
| 接口 | `backend/app/routers/` | 只收参数、调业务、回结果。请求和响应都有 Pydantic 模型（`backend/app/schemas/`） |
| 业务 | `backend/app/services/` | 采集、改写、审核、导出的具体逻辑 |
| 模型 | `backend/app/llm/` | 所有模型调用的唯一入口 |
| 检索 | `backend/app/retrieval/` | 查重和找风格样例共用的检索引擎 |
| 存储 | `backend/app/vectordb.py`、`style_store.py`、`draft_store.py` 等 | 文章库、风格库、草稿库，落在 `backend/data/` 的 JSON 文件里 |
| 发布 | `backend/app/publishers/website.py` | 把稿子发到 WordPress |

`backend/app/main.py` 只做组装：挂中间件、挂路由、托管前端构建产物。共享对象（各个库、任务管理器）在 `backend/app/state.py` 里，整个进程只建一次。

仓库里还有多平台文案、AI 检测这些「人话」的功能（`matrix`、`detector`、`humanize`），不在 BMI 流水线上，这里不讲。

## 一篇稿子怎么走

文章状态：`new`（刚采进来）→ `saved`（编辑确认要用）→ 生成草稿。草稿状态：`draft`（送审中）→ `approved` / `rejected` → `published`。

| 步骤 | 做什么 | 代码 | 出错时 |
|---|---|---|---|
| 1. 采集 | 按 `backend/config/clients.yaml` 里的源拉 RSS，抓正文 | `services/ingest.py`、`ingest.py`、`fetch.py` | 每个源单独记成败（`source_health.py`），一个源挂了不影响别的 |
| 2. 查重 | 先按文章 id（由 guid / url 算出）精确去重；再算内容和标题相似度，像的就记进 `possible_duplicate_of`，带上分数和方法 | `vectordb.is_seen`、`retrieval/dedup.py` | 只打标记，不丢文章，是不是重复由编辑判断 |
| 3. 选文 | 编辑在文章库确认要用的文章 | `routers/articles.py`（`/confirm`、`/ignore`） | 没确认的文章不能改写 |
| 4. 找风格样例 | 用原文去风格库里检索最像的几篇范文，算出风格画像和置信度 | `services/style.py`、`style_store.py` | 风格库为空或分数太低时，标出状态，照常改写 |
| 5. 改写 | 原文、样例、风格要求拼成提示词，调模型，要求返回固定字段的 JSON | `services/rewrite.py` | 见下面「校验和重试」 |
| 6. 核对 | 校验 JSON 字段；稿子里出现原文没有的数字，直接判不合格 | `services/rewrite_parse.py`、`fact_check.py` | 不合格就把原因发回模型重做一次，还不合格就报错，不出草稿 |
| 7. 送审 | 生成草稿，附上用到的样例、提示词版本、数字核对结果，进审核队列 | `draft_store.py` | — |
| 8. 审核 | 编辑打分、写意见、通过或退回；每次操作记日志 | `routers/drafts.py`、`edit_log.py` | — |
| 9. 导出 | 审核通过的稿子导出 CSV / JSON | `services/drafts.py` | 没通过的稿子不能导出 |
| 10. 发布 | 调 WordPress REST API 发成草稿或直接发布 | `publishers/website.py`、`routers/publish.py` | 账号没配、地址不合法，直接报错，不发请求 |

步骤 1 和 5 也能作为后台任务跑（`jobs.py`），工作台轮询进度。

## 模型层

- 业务代码只调 `llm.get_provider().chat(messages)`，不认识具体厂商。
- 换模型只改 `backend/.env`：`LLM_PROVIDER=deepseek`（默认）、`moonshot`，或 `openai_compat` 加自定义地址。设置页改了也立即生效。
- 错误分五类（`backend/app/llm/errors.py`）：超时、限流、鉴权失败、返回格式不对、服务不可用。每类带一句给编辑看的中文提示。
- 重试：限流（429）和请求根本没发出去（连不上）按退避重试，默认最多 3 次（`LLM_MAX_RETRIES`）。超时和 5xx 默认不重发，因为请求可能已经被处理；要重发用 `LLM_RETRY_TIMEOUTS`、`LLM_RETRY_SERVER_ERRORS` 打开。
- 每次调用记模型、Token 数、耗时，存进用量统计（`usage_store.py`）。

### 校验和重试

模型层的重试管「请求没成功」。改写还有一层管「请求成功了，但内容不合格」：

1. 解析 JSON，检查必填字段，检查长度，检查有没有写成「本文讲了……」这种转述口吻。
2. 把原文和稿子里的数字按数值比对（`1 billion` 和 `10 亿` 算同一个数）。稿子多出原文没有的数字，判不合格。
3. 不合格就把具体原因附在对话后面，让模型重做一次。第二次还不合格，接口返回 502 和原因。

## 检索层

查重和找风格样例用同一个引擎（`backend/app/retrieval/engine.py`），用 `RETRIEVAL_MODE` 切换：

| 模式 | 怎么算 |
|---|---|
| `hash`（默认） | 词的哈希向量 + 余弦相似度，不需要下载模型 |
| `bm25` | 关键词打分 |
| `dense` | 多语向量模型（默认 `paraphrase-multilingual-MiniLM-L12-v2`，中英马来文都能用） |
| `hybrid` | BM25 和向量两路合并 |

另外可以打开重排（`RERANK=on`，默认 `bge-reranker-base`）。模型只用本机已下载的，服务运行时不联网下模型。

每次检索都会往 `data/retrieval_log.jsonl` 写一行：查询、模式、前 50 个候选和分数、最终交出去的结果。查询里的密钥先打码再写。

哪种模式最好，由 `evaluation/` 里的评测决定，见 `evaluation/README.md`。

## 存储

所有数据都是 `backend/data/` 下的 JSON 文件，先写临时文件再改名，不会写出半截文件。

| 文件 | 存什么 |
|---|---|
| `store.json` | 采来的文章、确认状态 |
| `style_store.json` | 风格库范文和向量 |
| `draft_store.json` | 草稿、审核记录、发布记录 |
| `job_store.json` | 后台任务状态 |
| `usage_store.json` | 模型用量 |
| `edit_log.jsonl` | 编辑的修改和审核操作 |

代码里还留着 Pinecone 后端（`VECTOR_BACKEND=pinecone`），这是作业原型用的。新的检索引擎和语义查重只接在本地后端上。

## 后台任务

`backend/app/job_store.py`：线程池跑任务，状态是 `queued → running → succeeded / failed`，带进度和错误信息。进程重启时，没跑完的任务一律标成失败（中断），不会假装还在跑。任务参数落盘前会去掉像密钥的字段。

## 日志和追踪

- 每个请求有一个请求 ID（响应头 `X-Request-ID`），后台任务沿用创建它的那个请求的 ID。
- 日志是结构化 JSON，级别用 `LOG_LEVEL` 控制。
- 模型返回的错误文本里如果带了 key，打码后才进日志。

## 安全边界

- 密钥只放 `backend/.env`，不进仓库，不进日志，不进任务文件。
- 默认只有本机能调接口；局域网设备只能打开「发到手机」的单篇页面（`security.py`）。
- WordPress 地址只放行 https，而且必须解析到公网 IP；发请求前再查一次，不跟随跳转。

## 现在还没有的

这些是阶段三、四要做的：

- **发布前不卡审核**：`/drafts/{id}/publish`（导出）要求审核通过；`/publish`（发到 WordPress）只检查草稿存在，不检查状态。
- **没有工作流引擎**：步骤之间靠接口和后台任务串起来，没有统一的状态机、断点恢复和自动转人工。
- **存储是 JSON 文件**：适合单人本机用，多人同时用要换数据库。
- **没有登录和角色权限**：靠「只有本机能调」来限制。
- **部署只有一个容器**：`docker-compose.yml` 只起后端。
