# Newsroom AI：BMI 编辑部 AI 内容生产系统

给马来西亚中小企业媒体 BMI（SME Magazine、sme.asia）编辑部用的新闻改写流水线：采集 → 查重 → 找风格样例 → 改写 → 核对 → 人工审核 → 发布到 WordPress。机器出英文初稿，人拍板。

## 解决什么问题

BMI 编辑部现在三段全靠手工：上网找新闻、按编辑部风格改写、贴进 WordPress 发布。问题有五个：

- 没有 RSS 或 API，靠人找新闻；
- ChatGPT 和生图工具各用各的，没接进 CMS；
- 查重和风格参考全凭个人记忆；
- 高峰期人手、质量、时效同时吃紧；
- AI 产出需要人工审核，但缺少成体系的管控，带来质量、合规和成本风险。

另外，编辑把稿子贴进公网 AI，有知识产权外泄的风险。

这个项目来自 Monash FIT5233 的小组作业，客户方案选的是「中等程度 AI 转型、保留人工审核」。仓库里是课后用 FastAPI + React + LangGraph 重做的工程版。详见 [业务背景](docs/bmi/business-context.md)。

## 系统怎么工作

```mermaid
flowchart LR
    A[读文章] --> B[查重]
    B -->|疑似重复| C{重复确认<br>人}
    B -->|没有| D[找风格样例]
    C -->|继续| D
    C -->|不写了| X((结束))
    D --> E[改写<br>临时故障自动重试]
    E --> F[核对<br>数字不许多出来]
    F --> T[AI 腔检测<br>自研规则引擎]
    T -->|分数高| U[去 AI 腔<br>人话改写，数字锁]
    T -->|不高| G{人工审核<br>两版选一}
    U --> G
    G -->|退回| X
    G -->|通过| H[发布到 WordPress<br>同一稿只发一次]
    H --> X
```

- **工作流**：LangGraph 状态图，每一步的状态都存进检查点。人工节点用中断停下来，等编辑在工作台拍板。某一步失败了，修好原因后从这一步接着跑，前面的不重做。
- **模型**：默认 DeepSeek，改配置就能换 Kimi 或任意 OpenAI 兼容接口，不改业务代码。
- **检索**：查重和找风格样例共用一个检索引擎，可切换哈希向量、BM25、多语向量模型、混合检索、重排。
- **核对**：稿子里出现原文没有的数字，直接判不合格，打回让模型重做。
- **AI 腔**：自研检测给稿子打分；分数高就自动走人话改写去 AI 腔，审稿人两版选一。工作台另有「AI Rewrite」页，编辑可以随手粘贴一段文字改写、去 AI 腔、检测。
- **来稿**：除了新闻源，新闻稿、邮件来稿也能直接粘贴进流程，不用再贴进公网 AI。
- **审核关卡**：发 WordPress 只能发审核通过的草稿；同一篇稿子重复发，只发一次。
- **部署**：Docker Compose 起 PostgreSQL、API、nginx 三个服务，带登录、三种角色和审计日志。

详见 [系统架构](docs/bmi/architecture.md)。

## 怎么跑

本机（不用登录，SQLite）：

```bash
git clone https://github.com/qjia0033-dev/editer.git && cd editer
scripts/setup.sh      # 建 backend/.venv、装依赖、生成 backend/.env
```

在 `backend/.env` 里填 `DEEPSEEK_API_KEY=`，然后：

```bash
scripts/dev.sh        # 后端 :8000 + 工作台 :5173
```

打开 http://localhost:5173 ，默认进「Editorial Pipeline」页（界面默认英文，左下角可切中文）。

编辑部多人用（PostgreSQL + 登录）：

```bash
cp .env.compose.example .env          # 填数据库密码和第一个管理员
cp backend/.env.example backend/.env  # 填模型 key
docker compose up -d --build
```

打开 http://127.0.0.1:8080 。详见 [部署手册](docs/bmi/deployment-guide.md)。

## 效果怎么评测

| 评测项 | 现在 |
|---|---|
| 真实模型（DeepSeek）跑 30 篇英文稿 | 已测：修复数字核对的误判后，同一批跑三次，第一次输出就通过校验的是 30 / 30、30 / 30、29 / 30（修复前 25 / 30）；进审核队列 P50 6.5–7.0 秒、P95 9.0–9.5 秒；每篇约 0.002–0.003 美元 |
| 工作流可靠性：注入模型超时、模型乱回、检索为空、发布失败，看是自动恢复还是转人工 | 已测，10 种情况全部按预期处理；真实运行中 1 次请求卡住超时，被自动重试恢复 |
| AI 腔检测和去 AI 腔 | 已测：新闻稿 AI 腔分 0–4，自动模式不触发；总是做时 6 / 10 成功，4 篇被数字锁拦下、以初稿进审核 |
| 审核关卡、防重复发布、登录和角色权限 | 已测 |
| 查重、主题检索、风格样例召回：233 条人工标注，算 P/R/F1、Recall@K、MRR、nDCG | 评测脚本已就绪，人工标注进行中 |

检索评测用的是本机采集的 419 篇马来西亚财经新闻，代替 BMI 的历史文章（手上没有，也不能进仓库）。详见 [评测报告](docs/bmi/evaluation-report.md)。

## 已知限制

- 检索方案还没定：要等人工标注完成、跑完实验表，现在默认用哈希向量。
- 文章库、草稿库、风格库仍是 JSON 文件；放进 PostgreSQL 的是工作流状态、检查点、审计日志和账号。所以现在只能跑一个后端实例。
- Business Today 和 The Sun 的文章只抓到 RSS 摘要，没抓到全文。
- 工作台里还没有账号管理页，账号用命令行管（`python -m app.cli`）。
- 只在本机用 Docker Compose 跑通过，没有部署到公网服务器，没有接过真实的 WordPress。
- 没有做过编辑的用户测试；稿子里的事实还没有人工逐条核对过（数字已自动核对）。
- 真实模型的批量运行只有 30 篇、一个模型，其中 11 篇不是马来西亚媒体的文章。

## 文档

| 文档 | 讲什么 |
|---|---|
| [业务背景](docs/bmi/business-context.md) | 客户、现状流程、痛点、方案、作业原型和本仓库的对应 |
| [系统架构](docs/bmi/architecture.md) | 分层、工作流每一步、出错怎么办、存储、权限 |
| [Make.com 和 LangGraph 怎么选](docs/bmi/make-vs-langgraph.md) | 作业原型和这个版本差在哪、各自适合什么阶段 |
| [评测报告](docs/bmi/evaluation-report.md) | 每个指标怎么测、测到哪一步 |
| [部署手册](docs/bmi/deployment-guide.md) | 本机和 Docker Compose 两种跑法、账号、备份、排错 |
| [用户手册](docs/bmi/user-manual.md) | 给编辑和审稿人：每天怎么采集、走流程、审稿、导出和发布 |
| [录屏操作手册](docs/bmi/demo-runbook.md) | 录演示视频：准备、每一幕点哪里、会看到什么 |
| [检索评测说明](evaluation/README.md) | 语料、标注、实验脚本 |

## 目录

| 目录 | 是什么 | 技术 |
|---|---|---|
| `backend/` | 接口、工作流、检索、核对、发布 | Python · FastAPI · LangGraph |
| `frontend/` | 工作台 | React · Vite |
| `evaluation/` | 检索评测脚本 | Python |
| `deploy/` | nginx 配置 | |
| `site/` | 「人话」官网（同源项目，不属于编辑部系统） | React · Vite · Tailwind |

## 换模型

只改 `backend/.env`，不改代码，改完重启：

- 换型号：`REWRITE_MODEL=模型名`
- 换厂商：`LLM_PROVIDER=moonshot`（Kimi，另填 `MOONSHOT_API_KEY`）；任意 OpenAI 兼容接口用 `LLM_PROVIDER=openai_compat`，再填 `REWRITE_API_BASE_URL`、`REWRITE_API_KEY`、`REWRITE_MODEL`

工作台「设置」页也能改，保存后立即生效。

## 测试

```bash
scripts/test.sh                      # 后端 pytest + 工作台构建；不联网、不调模型，数据只写临时目录
scripts/test.sh -k workflow          # 参数原样传给 pytest
RUN_LIVE=1 scripts/test.sh -m live   # 用 .env 里的 key 真调一次模型
```

PostgreSQL 上的测试要先起一个库，再设 `TEST_DATABASE_URL`，见 `backend/tests/test_postgres.py` 开头的说明。

## 和「人话」的关系

代码和多平台文案工具「人话」同源。工作台里的文案矩阵、AI 检测、去 AI 味这几页是「人话」的功能，不在编辑部流水线上。各平台规则见 `backend/PLATFORMS.md`；接口说明和发布前要准备的授权见 `backend/README.md`。
