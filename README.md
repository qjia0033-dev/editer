# Newsroom AI · BMI 编辑部工作台

[试用筛选器](https://qjia0033-dev.github.io/newsroom-ai-portfolio/demo/#filter) · [打开审稿台](https://qjia0033-dev.github.io/newsroom-ai-portfolio/demo/) · [选稿计时](https://qjia0033-dev.github.io/newsroom-ai-portfolio/trial/) · [本地运行](#查看作品集与运行工作台) · [作品集](https://qjia0033-dev.github.io/newsroom-ai-portfolio/) · [PDF](https://qjia0033-dev.github.io/newsroom-ai-portfolio/Newsroom-AI.pdf)

在 Monash 的项目答辩中，我向马来西亚商业媒体 Business Media International（BMI）演示了 Make.com 采编原型。客户提到，编辑还需要一个筛选器。课后我用 React、FastAPI 和 LangGraph 独立开发了现在这版工作台。

**选稿。** 演示中有 10 篇虚构来稿。选「槟城商业通讯」和「未改写」后还剩 3 篇。点开一篇，送到审稿台，就能对照原文改标题。

**[五轮改写](https://qjia0033-dev.github.io/newsroom-ai-portfolio/#results)。** 本地用真实模型重复处理同一组 30 篇稿件，一次改写就送审的篇数依次为 25、25、30、30、29。

**[双窗口审批](https://github.com/qjia0033-dev/newsroom-ai-portfolio/blob/main/ENGINEERING.md)。** 编辑改稿后，审稿人从旧窗口提交的审批会被拦下。重新加载并核对当前版本后才能继续。

[![文章库按来源和改写状态筛出三篇来稿](site/public/portfolio/newsroom-filter.jpg)](https://qjia0033-dev.github.io/newsroom-ai-portfolio/demo/#filter)

演示无需登录，改写建议为预设样例，刷新后重置。多人审批只在工程版中验证，线上演示不连接模型或发布服务。

## 编辑选稿需要多久

[两轮计时试用](https://qjia0033-dev.github.io/newsroom-ai-portfolio/trial/)每轮提供 12 篇虚构来稿，随机安排逐篇查找和使用筛选器的顺序。网页在本机显示用时、漏选和误选。试用者可以下载匿名结果，网页不会上传。

目前没有经确认的编辑试用记录。模型送审速度不能推算编辑节省的工时。[试用方法与上线首周检查](docs/bmi/editor-pilot.md) · [离线汇总脚本](evaluation/editor_trial.py)

## 工程取舍

| 编辑部的问题 | 设计与验证 |
| --- | --- |
| 不同日期的汇率简讯很像，自动过滤可能漏稿 | 模型起草前先列出疑似重复报道，由编辑判断是否继续。[查看方案](https://qjia0033-dev.github.io/newsroom-ai-portfolio/#brief) |
| 范文里的事实可能混入新稿 | 我整理了 6 篇《SME Magazine》署名稿的双语写作笔记。范文只用于参考写法，数字仍回到本篇来稿核对。[查看产品截图](https://qjia0033-dev.github.io/newsroom-ai-portfolio/#workspace) |
| 改写超时后，编辑不想重新选稿 | 本地模拟连续四次超时，人工重试后第五次成功。读稿、查重和检索各执行一次。[回放故障测试](https://qjia0033-dev.github.io/newsroom-ai-portfolio/#replay) |

## 五轮改写测试

2026 年 11 月 13 日，我用 DeepSeek 在本机处理英文财经新闻。每轮 30 篇，三路并发。首次送审指只调用一次改写模型就进入人工审核队列。

| 轮次 | 首次送审 | 最终送审 | 送审耗时中位数 | 观察 |
| --- | ---: | ---: | ---: | --- |
| 初测 | 25 | 30 | 7.0 秒 | 5 篇需要再次改写 |
| 记录退回原因 | 25 | 30 | 8.0 秒 | 5 篇的电头日期都被误判为新增数字 |
| 加入发布日期 | 30 | 30 | 7.0 秒 | 漏写提醒增至 28 篇 |
| 仅在核对新增数字时使用日期 | 30 | 30 | 6.5 秒 | 漏写提醒降至 1 篇 |
| 后续运行 | 29 | 30 | 7.0 秒 | 1 篇因摘要式措辞重写 |

[切换五轮数据](https://qjia0033-dev.github.io/newsroom-ai-portfolio/#results) · [五轮原始汇总](https://github.com/qjia0033-dev/editer/tree/main/evaluation/results) · [试点方案](https://github.com/qjia0033-dev/editer/blob/main/docs/bmi/editor-pilot.md)

计时止于进入人工审核队列。WordPress 使用模拟接口，编辑工时、事实准确率和客户采用情况尚未实测。网页中的来稿为虚构示例，交互无需登录或模型密钥。

## 如何复测

首次运行 `scripts/setup.sh` 安装依赖。在 `frontend` 执行 `npm run install:ui` 安装 Chromium，回到仓库根目录运行 `RUN_UI=1 scripts/test.sh`。已有兼容浏览器时可用 `BROWSER_EXECUTABLE` 指定路径。测试脚本默认使用 `backend/.venv/bin/python`，也可用 `PYTHON` 指定装好依赖的 Python 解释器绝对路径。

双窗口测试使用本地模拟来稿和预设模型回复。编辑先把 12 家店改为 120 家，旧窗口尝试批准。测试确认提交被拦截，撤销后旧窗口也无法覆盖新稿，重新核对后才可通过。

单独构建选稿计时页可在 `frontend` 目录执行 `npm run build:trial`。在仓库根目录运行 `python3 evaluation/editor_trial.py` 可检查是否提供了可用记录。原始记录只在本机保存，不要提交到 GitHub。

## 工程资料

| 想了解什么 | 从这里开始 |
| --- | --- |
| 如何评估采编方案和试点成本 | [业务背景与原刊索引](docs/bmi/business-context.md) |
| 工作流在哪些步骤暂停或重试 | [系统架构](docs/bmi/architecture.md) |
| 为什么从课程原型走向工程版 | [原型与工程版比较](docs/bmi/make-vs-langgraph.md) |
| 编辑怎样选稿、审稿、退回 | [工作台使用手册](docs/bmi/user-manual.md) |
| 如何演示一篇稿子的完整流程 | [演示手册](docs/bmi/demo-runbook.md) |
| 怎样核对速度、成本与异常恢复 | [评测报告](docs/bmi/evaluation-report.md) |
| 如何启动和配置服务 | [部署手册](docs/bmi/deployment-guide.md) |

本地工程版使用 React、FastAPI、LangGraph 和 SQLite。Docker Compose 可接入 PostgreSQL。WordPress 发布已通过模拟接口测试，客户生产环境和真实站点发布尚未验证。

## 查看作品集与运行工作台

[审稿台交互验收与复测方法](docs/bmi/desk-ui.md)

工作台和稿件默认使用中文，英文仍可选。演示版只使用预设稿件，不连接后端。要离线演示，在 `frontend` 目录运行 `npm run build:demo` 后打开 `dist-demo/index.html`。

点击页首链接即可浏览公开案例。从源码构建请参阅[作品集说明](site/README.md)。运行编辑工作台请按下列步骤操作。

准备 Python 3.11 及以上版本与 Node.js 20 及以上版本。在仓库根目录执行以下命令。

```bash
scripts/setup.sh
```

在 `backend/.env` 填写 `DEEPSEEK_API_KEY`，然后启动工作台。

```bash
scripts/dev.sh
```

用浏览器打开 [本地工作台](http://localhost:5173)。在仓库根目录运行 `scripts/test.sh` 可执行离线后端测试，并构建工作台和作品集。
