# Newsroom AI · BMI 编辑部工作台

[在线翻阅 PDF](docs/Newsroom-AI-Portfolio.pdf) · [下载互动网页](https://github.com/qjia0033-dev/editer/releases/latest/download/Newsroom-AI.html) · [项目背景与个人贡献](docs/bmi/business-context.md) · [实验记录](docs/bmi/evaluation-report.md)

<img src="site/public/portfolio/cover.webp" alt="编辑校样与红铅笔" width="100%">

我为马来西亚商业媒体 Business Media International（BMI）独立设计并开发了 Newsroom AI。编辑可以在一个工作台里选来稿、核对数字、签发稿件，再将审定稿送入 WordPress。

## 从来稿到签发

编辑可以从新闻源选稿，也可以粘贴一封新闻邮件。遇到疑似重复报道，系统先列出相似原稿，由编辑决定是否继续。通过选题后，系统检索编辑部范文、生成初稿，把原文和稿件并排呈现，标出需要复核的数字。审稿人可以编辑、批准或退回稿件，批准后才可发往 WordPress。

![本地演示环境中的编辑部工作台，示例稿件停在人工审核](site/public/portfolio/workflow.webp)

本地演示环境中，一篇虚构的槟城家具零售新闻已完成改写，正在等待人工审核。

我还从 BMI 旗下 *SME Magazine* 选了 6 篇署名稿，逐篇核对作者和页码。在工作台的「风格库」里，可以打开原刊对照，也可以选择一条笔记作为下一篇稿件的写作提示。[查看六篇原刊与阅读笔记](docs/bmi/business-context.md#数据)

## 我的工作

项目始于 Monash FIT5233 课程，我根据编辑部的采编流程设计方案，用 Make.com 搭建可运行的原型，并在客户答辩中主讲演示。[业务背景](docs/bmi/business-context.md)

课后，我用 React 和 FastAPI 开发了工作台，再用 LangGraph 把每一步的进度保存下来。编辑可以在同一页核对原稿和初稿。模型请求失败时，编辑也可以从中断处继续，省去重新选稿和检索的步骤。[架构与实现](docs/bmi/architecture.md)

## 一次实测

2026 年 11 月 13 日，我在本机用 DeepSeek 处理了 30 篇英文财经新闻，记录每篇稿件进入审核队列的用时和模型费用。表中数据取自修正日期核对规则后的同一轮运行。[原始运行记录](evaluation/results/experiments_live_20261113-145523.md)

| 观察项 | 结果 |
| --- | --- |
| 进入人工审核队列 | 30 / 30 篇 |
| 从启动到进入审核队列 | 中位数 6.5 秒，95 分位数 9.0 秒 |
| 按当次模型用量估算的平均费用 | 每篇 0.0018 美元，该批次输入缓存命中率为 95.4% |

在记录退回原因的一轮测试中，有 5 篇稿子被要求重写。校验器把稿件电头引用的原文发布日期当成了新增数字。我把原文发布日期纳入核对范围，再用同一批稿件复测。上表这一轮全部首轮通过。测试计时止于进入审核队列。实际编辑工时、稿件事实准确率和客户采用情况尚无实测数据。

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
