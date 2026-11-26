# Newsroom AI · BMI 编辑部工作台

[在线翻阅 PDF](docs/Newsroom-AI-Portfolio.pdf) · [下载互动网页](https://github.com/qjia0033-dev/editer/releases/download/portfolio-2026-11/Newsroom-AI.html) · [项目背景与个人贡献](docs/bmi/business-context.md) · [实验记录](docs/bmi/evaluation-report.md)

<img src="site/public/portfolio/cover.webp" alt="编辑校样与红铅笔" width="100%">

在马来西亚商业媒体 Business Media International（BMI），编辑要自己找新闻、翻旧稿确认有没有写过，再按刊物风格改稿，把审定稿录入 WordPress。Newsroom AI 把来稿、参考范文、初稿和审核记录放在同一条流程里。

## 从来稿到签发

编辑可以从新闻源选稿，也可以粘贴一封新闻邮件。遇到疑似重复报道，系统先列出相似原稿，由编辑决定是否继续。通过选题后，系统检索编辑部范文、生成初稿，把原文和稿件并排呈现，标出需要复核的数字。审稿人可以编辑、批准或退回稿件，批准后才可发往 WordPress。

![本地演示环境中的编辑部工作台，示例稿件停在人工审核](site/public/portfolio/workflow.webp)

本地演示环境中，一篇虚构的槟城家具零售新闻已完成改写，正在等待人工审核。

## 我的工作

这是在 Monash FIT5233 课程中启动的四人小组项目。我负责方案设计、搭建可运行的原型，并主讲客户答辩。商业报告由四人共同完成。[业务背景](docs/bmi/business-context.md)

课程原型用 Make.com 串起 RSS、Pinecone、Kimi 和 Google Sheets。课后工程版会在人工审核环节暂停，等待审稿人的决定，并保存每一步的进度。一次模型请求超时后，编辑可以从中断处继续，已经完成的选题和资料检索无需重做。[架构与实现](docs/bmi/architecture.md)

## 一次实测

2026 年 11 月 13 日，在本机用 DeepSeek 处理 30 篇英文财经新闻。表中数据取自修正日期核对规则后的同一轮运行。[原始运行记录](evaluation/results/experiments_live_20261113-145523.md)

| 观察项 | 结果 |
| --- | --- |
| 进入人工审核队列 | 30 / 30 篇 |
| 从启动到进入审核队列 | 中位数 6.5 秒，95 分位数 9.0 秒 |
| 按当次模型用量估算的平均费用 | 每篇 0.0018 美元，该批次输入缓存命中率为 95.4% |

在记录退回原因的一轮测试中，有 5 篇稿子被要求重写。校验器把稿件电头引用的原文发布日期当成了新增数字。修正后，同一批稿子在上述运行中全部首轮通过。测试计时止于进入审核队列。实际编辑工时、稿件事实准确率和客户采用情况尚无实测数据。

## 工程资料

| 想了解什么 | 从这里开始 |
| --- | --- |
| 为什么从课程原型走向工程版 | [原型与工程版比较](docs/bmi/make-vs-langgraph.md) |
| 编辑怎样选稿、审稿、退回 | [工作台使用手册](docs/bmi/user-manual.md) |
| 如何演示一篇稿子的完整流程 | [演示手册](docs/bmi/demo-runbook.md) |
| 怎样核对速度、成本与异常恢复 | [评测报告](docs/bmi/evaluation-report.md) |
| 如何启动和配置服务 | [部署手册](docs/bmi/deployment-guide.md) |

本地工程版使用 React、FastAPI、LangGraph 和 SQLite。Docker Compose 可接入 PostgreSQL。WordPress 发布已通过模拟接口测试，客户生产环境和真实站点发布尚未验证。

## 查看作品集与运行工作台

从页首下载互动网页后，用浏览器打开即可离线查看。从源码构建请参阅[作品集说明](site/README.md)。运行编辑工作台请按下列步骤操作。

准备 Python 3.11 及以上版本与 Node.js 20 及以上版本。在仓库根目录执行以下命令。

```bash
scripts/setup.sh
```

在 `backend/.env` 填写 `DEEPSEEK_API_KEY`，然后启动工作台。

```bash
scripts/dev.sh
```

用浏览器打开 [本地工作台](http://localhost:5173)。在仓库根目录运行 `scripts/test.sh` 可执行离线后端测试，并构建工作台和作品集。
