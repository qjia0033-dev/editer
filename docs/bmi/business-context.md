# BMI 编辑部工作台

我把 RSS 接进编辑部工作台。每个来源可以绑定一套写法，单篇也能另提要求。

[看 RSS 来源](https://qjia0033-dev.github.io/newsroom-ai-portfolio/demo/#sources) · [挑一篇来稿](https://qjia0033-dev.github.io/newsroom-ai-portfolio/demo/#filter) · [试试改写](https://qjia0033-dev.github.io/newsroom-ai-portfolio/demo/#write) · [对照原文](https://qjia0033-dev.github.io/newsroom-ai-portfolio/demo/#source)

答辩时，马来西亚商业媒体 BMI 提出，编辑要先筛稿，再把选中的稿件交给 AI。

## 这个仓库是什么

我在 Monash FIT5233 课程里设计采编方案，用 Make.com 搭建原型，主讲客户答辩。课后我独立开发了 Newsroom AI，把 RSS 采集、风格绑定、按要求改写和人工审核放在同一套工作台里。

## 客户

Business Media International（BMI）旗下有 *SME Magazine* 和 sme.asia。这次项目围绕编辑如何为网站选稿、改写和发布展开。

## 现在的流程

下表记录项目调研时的编辑流程。

| 环节 | 编辑的工作 |
| --- | --- |
| 找新闻 | 上网找线索，用多个来源交叉核实 |
| 改稿 | 按编辑部写法改写、起标题，有时用 ChatGPT 润色 |
| 发稿 | 在 WordPress 录入正文，配图、设分类和发布时间 |

## 痛点

同一天的新闻可能被多家媒体转载，不同日期的汇率快讯也可能只差几个字。编辑既要排除重复，又要避免漏掉新的报道。

我把筛选和查重分开。先由编辑按来源、改写状态和主题选稿。进入改写流程后，若有相似旧稿，工作台停下来让编辑比对，再决定是否继续。

## 选了哪个方案

同一来源常用的写作要求只需保存一次。例如，财经稿优先写当季数字，人物采访则可以改用问答体。系统按本篇的设置检索范文和生成初稿。编辑负责选稿、核实事实，审稿人负责签发。

课程方案按 12 周、三个阶段设计试点，模型与平台服务预算为每月 40–100 美元。[第一周怎样检查漏稿](editor-pilot.md#第一周先盯什么)

## 课程原型

答辩时，我演示了一条来稿怎样进入复核表。

1. RSS / Feedly 提供来稿，Make.com 编排流程。
2. Pinecone 从 `sme-source-news` 的 8 条样例里查重，从 `sme-style` 的 5 条样例里找写作参考。
3. Kimi 生成草稿，Make.com 解析 JSON 后写入 Google Sheets。
4. 编辑查看查重结果、写作参考和待复核的草稿。

## 课后的工程实现

我用 React 写界面，用 FastAPI 处理请求，LangGraph 负责暂停、恢复和记录进度。[为什么更换工作流](make-vs-langgraph.md) · [系统架构](architecture.md)

| 编辑要做的事 | 对应实现 |
| --- | --- |
| 收集和筛选来稿 | [来源采集](../../backend/app/services/ingest.py)与[文章库](../../frontend/src/pages/Library.jsx)分开。按主题筛选走 [FastAPI 接口](../../backend/app/routers/articles.py) |
| 给订阅源绑定默认写法 | [来源设置](../../frontend/src/pages/Sources.jsx)保存默认库和写作要求。[单篇覆盖测试](../../backend/tests/test_source_style.py)核对模型收到的范文和要求 |
| 重新判断相似报道 | [语义查重](../../backend/app/retrieval/dedup.py)标记有待确认的稿件，保留原文 |
| 参考编辑部的写法 | [范文检索](../../backend/app/services/style.py)找样例，原刊选读可带入写作提示 |
| 用已有新闻或粘贴的来稿生成初稿 | [工作流](../../backend/app/agents/editorial_graph.py)调用[改写服务](../../backend/app/services/rewrite.py)，默认模型为 DeepSeek |
| 核对数字 | [数字检查](../../backend/app/fact_check.py)区分标题和正文，单独核对日期 |
| 重新确认改过的稿件 | [审核接口](../../backend/app/agents/runs.py)检查稿件版本，[草稿接口](../../backend/app/routers/drafts.py)支持评分、退回和导出 |
| 审核后发布 | [发布检查](../../backend/app/review_gate.py)验证审核状态，按草稿、平台和发布方式查找既有成功记录。[WordPress 接口](../../backend/app/publishers/website.py) |

## 数据

我从 BMI 出版的英文刊物 *SME Magazine* 中选出 6 篇署名稿，核对了原刊目录、作者和印刷页码，并为每篇写了中英文阅读笔记。工作台的「风格库」可以直接查阅这些资料。[BMI 旗下刊物](https://businessmedia.asia/our-brands/digital-print-media/) · [六篇原刊索引](../../backend/app/resources/bmi-style-sources.json)

| 原刊 | 选读稿件与印刷页码 | 我参考的写法 |
| --- | --- | --- |
| [第 81 期](https://fliphtml5.com/ywtev/wjhm/Issue_81/) | Tara Yean 的马来西亚数据中心报道，第 25–27 页。Dafizeck Daud 的中小企业银行服务文章，第 46–47 页 | 前者用投资额交代行业规模，再引用研究解释基础设施条件。后者把银行能采取的做法拆成五项。 |
| [第 76 期 · AFFIN 专访内页](https://fliphtml5.com/ywtev/eyws/.SME_Magazine_Issue_76/26/) | Dafizeck Daud 采访 AFFIN 总裁，文章从第 22 页开始 | 先交代转型背景，再以问答呈现当事人观点。写利润时给出年份和统计口径。 |
| [第 72 期 · 总编手记](https://fliphtml5.com/ywtev/cqob/Issue_72_%282023%29/5/) | William Ng 谈企业主的社会责任，第 4–5 页 | 从演说里的一个问题切入，再联系马来西亚读者。这篇归为署名评论。 |
| [2020 年 9 月马来西亚版 · 整期 PDF](https://sme.asia/en/wp-content/uploads/1612/51/SME-MY-SEP20.pdf) | Ong Xiang Hong 的餐饮行业分析，第 22–25 页，以及远程经营专题，第 30–33 页 | 一篇用经营问题组织行业趋势，另一篇用团队实例解释远程经营，再比较成本、人才和沟通。 |

表中为印刷页码。索引中的日级日期来自数字版上架记录，2020 年 9 月来自原刊封面。原文可从链接打开。编辑可以将一条结构观察带入下一篇稿件的写作提示，在启动流程前修改或清空。稿件里的事实仍来自本篇来稿。

工作台预设了 Malay Mail、Free Malaysia Today、The Sun 和 Business Today 的新闻源。此前的检索和去重实验使用当时在本机整理的语料，以上六篇未计入历史实验结果。[新闻源配置](../../backend/config/clients.yaml) · [实验数据说明](../../evaluation/README.md)

## 进度

[在线工作台](https://qjia0033-dev.github.io/newsroom-ai-portfolio/demo/)可试来源绑定、选稿和改写。另开[审稿台](https://qjia0033-dev.github.io/newsroom-ai-portfolio/demo/#desk)可核对标题、审核并导出。工程版在本机验证了[双窗口审批冲突](../../frontend/tests/revisions.cjs)、[故障恢复](../../backend/tests/test_workflow.py)和[多人权限](deployment-guide.md#四验证记录)。[五轮实测](evaluation-report.md)使用同一组 30 篇英文稿，单独记录了模型耗时与费用。

[返回项目](../../README.md)
