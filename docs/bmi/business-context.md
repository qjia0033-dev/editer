# BMI 编辑部 AI 内容生产系统：业务背景

## 这个仓库是什么

这个仓库是「BMI 编辑部 AI 内容生产系统」。代码和多平台文案工具「人话」同源，这里只讲编辑部这条流水线：采集 → 去重 → 风格样例 → 改写 → 核对 → 人工审核 → 发布。

项目来自 Monash FIT5233 的小组作业（4 人），客户是 BMI。作业时做了方案和一个低代码原型；这个仓库是课后用 FastAPI + React 重做的工程版。两者分开说明，见下文。

## 客户

BMI（Business Media International）是马来西亚的中小企业媒体，旗下有 SME Magazine 和 sme.asia。目标是把 sme.asia 做成核心数字内容平台。

## 现在的流程

三个阶段，全靠手工。

| 阶段 | 编辑现在怎么做 |
|---|---|
| 1. 找新闻 | 上网搜，判断能不能用，再找多个外部来源核实 |
| 2. 改写 | 按编辑部风格改写、起标题；有时临时用 ChatGPT 润色 |
| 3. 发布 | 贴进 WordPress 后台，找图或做图（有时临时用 AI 生图），填分类、标签、发布时间，然后发布 |

## 痛点

| 痛点 | 具体情况 |
|---|---|
| Manual intake | 没有 RSS 或 API，新闻靠手工找 |
| Fragmented AI use | ChatGPT 和生图工具各用各的，没接进 CMS |
| No reusable memory | 查重和风格参考全凭个人判断，没有可复用的库 |
| Scaling pressure | 高峰期人手、质量、时效同时吃紧 |
| Governance gap | 需要人工审核、来源可追溯、成本可控 |

另外，编辑把稿子贴进公网 AI，有知识产权外泄的风险。

## 选了哪个方案

在几种自动化程度的方案里，推荐 Option 2：中等程度的 AI 转型。机器负责采集、查重、找样例、出初稿，发布前保留人工审核。

- 试点成本：约每月 40–100 美元（模型和服务费）。
- 落地路线：12 周，分三个阶段。
- 预期效果：处理能力 +300%、上线时间 −70%。这两个数字是作业里的测算，不是实测。

## 作业时的原型

用低代码工具串起来，能跑通一条稿子：

1. RSS / Feedly 拉新闻
2. Make.com 编排整条流程
3. Pinecone 查重：namespace `sme-source-news`，8 条
4. Pinecone 找风格样例：namespace `sme-style`，5 条
5. Kimi（Moonshot）改写
6. 解析成 JSON
7. 写进 Google Sheets，编辑在表里人工复核

另有一个静态网页，给客户演示用。

我负责方案设计、可运行原型和客户答辩主讲；商业报告是小组一起写的。

## 课后重做：这个仓库

作业时没有这套代码。课后用 FastAPI（后端）+ React（工作台）重做，把原型里每个节点换成能测试、能换模型的代码：

| BMI 流程节点 | 原型里 | 这个仓库里 |
|---|---|---|
| 采集 | RSS / Feedly + Make.com | `backend/app/ingest.py`、`backend/app/routers/sources.py` |
| 去重 | Pinecone `sme-source-news` | `backend/app/vectordb.py`、`backend/app/retrieval/dedup.py`，疑似重复的稿子标 `possible_duplicate_of` |
| 风格样例 | Pinecone `sme-style` | `backend/app/style_store.py`、`backend/app/routers/style.py` |
| 改写 | Kimi | `backend/app/routers/rewrite.py`、`backend/app/services/rewrite.py`；默认 DeepSeek，可换 Kimi 或任意 OpenAI 兼容接口 |
| 数字核对 | 无 | `backend/app/fact_check.py`：稿子里的数字必须在原文里找得到 |
| 人工审核 | Google Sheets | `backend/app/routers/drafts.py`：approve / reject / review，可导出 CSV / JSON |
| 发布 | 编辑手动贴 WordPress | `backend/app/publishers/website.py` |

## 数据

手上没有 BMI 的历史文章，仓库里也不放。检索和去重的评测，用本机采集的马来西亚财经新闻代替（Malay Mail、Free Malaysia Today、The Sun、东方日报等，来源和抓取规矩见 `evaluation/README.md`）。语料和标注只留本机，不进仓库。

## 进度

| 阶段 | 内容 | 状态 |
|---|---|---|
| 一 | 工程基线：模型 Provider、请求 ID 和日志、Schema、pytest、启动脚本 | 已完成（`1c9fb5e`） |
| 二 | 可评测的检索：BM25 / 向量 / 混合 / 重排可切换，检索日志，评测脚本 | 代码已完成（`4b29cda`）；中文子集人工标注进行中 |
| 三 | 用 LangGraph 把各节点串成有状态的工作流 | 未开始 |
| 四 | PostgreSQL；用 Docker Compose 编排前端、API、数据库；鉴权和监控 | 未开始（现有 `docker-compose.yml` 只起后端一个容器） |

人工标注存在 `evaluation/data/labels.json`，评测脚本只读这一份。`evaluation/data/labels_claude.json` 是模型标的，单独存放。
