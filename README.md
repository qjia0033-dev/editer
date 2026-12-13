# Newsroom AI · 编辑先选稿，AI 再写初稿

马来西亚商业媒体 BMI 在答辩时提出，来稿送给 AI 之前，编辑需要先筛一遍。

## 10 篇来稿 → 筛出 3 篇 → 只改写 1 篇

**[试用筛选器](https://qjia0033-dev.github.io/newsroom-ai-portfolio/demo/#filter)** · [审稿台](https://qjia0033-dev.github.io/newsroom-ai-portfolio/demo/) · [计时试用](https://qjia0033-dev.github.io/newsroom-ai-portfolio/trial/) · [作品集](https://qjia0033-dev.github.io/newsroom-ai-portfolio/) · [PDF](https://qjia0033-dev.github.io/newsroom-ai-portfolio/Newsroom-AI.pdf) · [本地运行](#查看作品集与运行工作台)

[![从文章库选一篇交给 AI 模拟改写](site/public/portfolio/newsroom-filter.jpg)](https://qjia0033-dev.github.io/newsroom-ai-portfolio/demo/#filter)

筛选和预览不触发改写。点开一篇，选「模拟 AI 改写这篇」。演示用虚构来稿和预设初稿。

## 我的实现

我用 Make.com 搭了答辩原型，课后用 React、FastAPI 和 LangGraph 独立开发了工作台。

| 要验证的事 | 结果 |
| --- | --- |
| [哪些稿件会交给 AI](backend/tests/test_before_rewrite.py) | 筛选时没有改写请求。启动后，只有选中的稿件进入改写。 |
| [五轮改写](https://qjia0033-dev.github.io/newsroom-ai-portfolio/#results) | 同一组 30 篇真实财经新闻，一次改写就送审的篇数分别为 25、25、30、30、29。 |
| [两人同时审稿](https://github.com/qjia0033-dev/newsroom-ai-portfolio/blob/main/ENGINEERING.md) | 内容一变，旧窗口就不能签发新版。 |

[两轮计时练习](https://qjia0033-dev.github.io/newsroom-ai-portfolio/trial/)只测选稿。暂无客户实测数据。[试用方法](https://github.com/qjia0033-dev/editer/blob/main/docs/bmi/editor-pilot.md) · [离线汇总](https://github.com/qjia0033-dev/editer/blob/main/evaluation/editor_trial.py)

<details>
<summary>工程取舍与五轮测试明细</summary>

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

</details>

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
