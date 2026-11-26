# BMI 编辑部 AI 内容生产系统：业务背景

## 这个仓库是什么

BMI 编辑部工作台把新闻采集、重复确认、风格参考、改写、数字核对、人工审核和发布串成一条流程。

这个工作台是我为 Monash FIT5233 课程中的 BMI 编辑部案例独立完成的产品。课程阶段，我设计了采编方案和原型。课程结束后，我继续把它做成可运行、可验证的工作台。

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
| Governance gap | AI 产出需要人工审核，但缺少成体系的管控，带来质量、合规和成本风险 |

另外，编辑把稿子贴进公网 AI，有知识产权外泄的风险。

## 选了哪个方案

我选择把搜集来稿、查重、找范文和起草交给系统，把是否发稿的决定留给审稿人。这是方案里的第二种选择。

- 试点成本：约每月 40–100 美元（模型和服务费）。
- 落地路线：12 周，分三个阶段。
- 业务目标是增加可处理的来稿量、缩短发布周期。编辑工时和上线周期尚未做对照测试。

## 课程原型

我用 Make.com 把一篇来稿从新闻源送进编辑的复核表，流程分成七步。

1. RSS / Feedly 拉新闻
2. Make.com 编排整条流程
3. Pinecone 查重：namespace `sme-source-news`，8 条
4. Pinecone 找风格样例：namespace `sme-style`，5 条
5. Kimi（Moonshot）改写
6. 解析成 JSON
7. 写进 Google Sheets，编辑在表里人工复核

客户答辩由我主讲。我用演示网页展示查重结果、匹配的风格样例、改写稿和待复核记录。

## 课后的工程实现

我用 FastAPI 开发后端，用 React 编写编辑界面，再把原型中的步骤写成 LangGraph 工作流。每一步都有检查点，服务中断后还能找回进度。到了审核环节，系统会等待审稿人作出决定。[系统架构](architecture.md)

| BMI 流程节点 | 原型里 | 这个仓库里 |
|---|---|---|
| 编排 | Make.com | `backend/app/agents/`：LangGraph 状态图，带重试、人工节点和断点恢复 |
| 采集 | RSS / Feedly | `backend/app/ingest.py`、`backend/app/routers/sources.py` |
| 去重 | Pinecone `sme-source-news` | `backend/app/vectordb.py`、`backend/app/retrieval/dedup.py`，疑似重复的稿子标 `possible_duplicate_of` |
| 风格样例 | Pinecone `sme-style` | `backend/app/style_store.py`、`backend/app/routers/style.py` |
| 改写 | Kimi | `backend/app/routers/rewrite.py`、`backend/app/services/rewrite.py`；默认 DeepSeek，可换 Kimi 或任意 OpenAI 兼容接口 |
| 数字核对 | 无 | `backend/app/fact_check.py`：稿子里的数字必须在原文里找得到 |
| 来稿入口 | 编辑把稿子贴进公网 AI | 流程页「粘贴来稿」：新闻稿、邮件来稿走同一条流程 |
| 人工审核 | Google Sheets | 工作流的 `human_review` 节点 + `backend/app/routers/drafts.py`：通过 / 退回 / 评分，可导出 CSV / JSON；审核要审稿人角色 |
| 发布 | 编辑手动贴 WordPress | `backend/app/publishers/website.py`；只发审核通过的稿子，同一稿只发一次（`review_gate.py`） |

## 数据

我从 BMI 出版的英文刊物 *SME Magazine* 中选出 6 篇署名稿，核对了原刊目录、作者和印刷页码，并为每篇写了中英文阅读笔记。工作台的「风格库」可以直接查阅这些资料。[BMI 旗下刊物](https://businessmedia.asia/our-brands/digital-print-media/) · [六篇原刊索引](../../backend/app/resources/bmi-style-sources.json)

| 原刊 | 选读稿件与印刷页码 | 我参考的写法 |
| --- | --- | --- |
| [第 81 期](https://fliphtml5.com/ywtev/wjhm/Issue_81/) | Tara Yean 的马来西亚数据中心报道，第 25–27 页；Dafizeck Daud 的中小企业银行服务文章，第 46–47 页 | 前者用投资额交代行业规模，再引用研究解释基础设施条件。后者把银行能采取的做法拆成五项。 |
| [第 76 期 · AFFIN 专访内页](https://fliphtml5.com/ywtev/eyws/.SME_Magazine_Issue_76/26/) | Dafizeck Daud 采访 AFFIN 总裁，文章从第 22 页开始 | 先交代转型背景，再以问答呈现当事人观点；写利润时给出年份和统计口径。 |
| [第 72 期 · 总编手记](https://fliphtml5.com/ywtev/cqob/Issue_72_%282023%29/5/) | William Ng 谈企业主的社会责任，第 4–5 页 | 从演说里的一个问题切入，再联系马来西亚读者。这篇归为署名评论。 |
| [2020 年 9 月马来西亚版 · 整期 PDF](https://sme.asia/en/wp-content/uploads/1612/51/SME-MY-SEP20.pdf) | Ong Xiang Hong 的餐饮行业分析，第 22–25 页，以及远程经营专题，第 30–33 页 | 一篇用经营问题组织行业趋势，另一篇用团队实例解释远程经营，再比较成本、人才和沟通。 |

表中为印刷页码。索引中的日级日期来自数字版上架记录，2020 年 9 月来自原刊封面。原文可从链接打开。编辑可以将一条结构观察带入下一篇稿件的写作提示，在启动流程前修改或清空。稿件里的事实仍来自本篇来稿。

工作台另订阅 Malay Mail、Free Malaysia Today、The Sun 和 Business Today 的新闻源。此前的检索和去重实验使用当时在本机整理的语料，以上六篇未计入历史实验结果。[新闻源配置](../../backend/config/clients.yaml) · [实验数据说明](../../evaluation/README.md)

## 进度

| 阶段 | 内容 | 状态 |
|---|---|---|
| 一 | 工程基线：模型 Provider、请求 ID 和日志、Schema、pytest、启动脚本 | 已完成 |
| 二 | 可评测的检索：BM25 / 向量 / 混合 / 重排可切换，检索日志，评测脚本 | 代码已完成；中文子集人工标注进行中 |
| 三 | LangGraph 工作流：条件路由、节点重试、人工节点、检查点和断点恢复、发布防重复、故障注入 | 已完成，故障测试见 [evaluation-report.md](evaluation-report.md) |
| 四 | PostgreSQL；Docker Compose 编排 nginx、API、数据库；登录、三种角色、审计日志 | 已完成，本机用 Docker Compose 跑通；没有部署到公网 |
| 五 | 交付资产：业务说明、架构、评测报告、部署手册、录屏手册 | 文档已写；真实模型跑过 4 批各 30 篇；检索部分等标注完成再补；Demo 视频还没录 |

人工标注存在 `evaluation/data/labels.json`，评测脚本只读这一份。`evaluation/data/labels_claude.json` 是模型标的，单独存放。
