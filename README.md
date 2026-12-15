# Newsroom AI ｜ 编辑工作台

编辑挑稿，AI 按栏目写初稿。审稿时点一下数字，就能把改写稿和来稿放在一起读。

**[打开改写台](https://qjia0033-dev.github.io/newsroom-ai-portfolio/demo/#write/compare)**　·　[核对一篇稿](https://qjia0033-dev.github.io/newsroom-ai-portfolio/demo/#figures)　·　[看两分钟操作](https://qjia0033-dev.github.io/newsroom-ai-portfolio/walkthrough.mp4)　·　[本地运行](#查看作品集与运行工作台)

[![在数字出处里对照标题与来稿。12 家店在第三季度已经开业](site/public/portfolio/figures.png)](https://qjia0033-dev.github.io/newsroom-ai-portfolio/demo/#figures)

## 12 家店已经开了，标题却说要等到明年

来稿说第三季度新开了 12 家店，明年计划继续扩张。初稿把它写成了「明年再开 12 家店」。单查数字查不出这个错。我把两边的原句放在一起，编辑可以改标题、退回稿件，也能下载这一版的核对记录。

在莫纳什大学课程答辩上，马来西亚商业媒体 BMI 希望先让编辑挑选来稿。我在课后独立开发了这套工作台。React 负责选稿和审核，FastAPI 接收请求，LangGraph 记录每一步的进度。[查看流程图](docs/bmi/architecture.md) · [部署与交接](docs/bmi/deployment-guide.md)

## 范文选得对吗

我用 12 篇模拟来稿各试两种写法。全库查找，第一篇范文选对 12 次。限定栏目后，选对 23 次。另用 40 对稿件测重复提醒，原文转载 10 对都被发现，同一件事换一种写法的 10 对都漏掉了。[逐项结果](docs/bmi/retrieval-check.md) · [五轮真实模型改写记录](docs/bmi/evaluation-report.md)

## 改写流程和测试

| 操作 | 代码 | 验证 |
| --- | --- | --- |
| [订阅来源，绑定风格](https://qjia0033-dev.github.io/newsroom-ai-portfolio/demo/#sources) | [FastAPI 保存默认设置](backend/app/routers/sources.py#L62-L76) | [采集到模型输入](backend/tests/test_source_style.py#L58-L97) |
| [从来稿里选一篇](https://qjia0033-dev.github.io/newsroom-ai-portfolio/demo/#filter) | [React 文章库](frontend/src/pages/Library.jsx) | [只改写选中的稿件](backend/tests/test_before_rewrite.py#L38-L57) |
| [指定本篇写法](https://qjia0033-dev.github.io/newsroom-ai-portfolio/demo/#write) | [单篇要求优先](backend/app/services/style.py#L28-L47) | [覆盖与解绑](backend/tests/test_source_style.py#L99-L137) |
| [匹配范文](https://qjia0033-dev.github.io/newsroom-ai-portfolio/demo/#voice) | [LangGraph 检索](backend/app/agents/editorial_graph.py#L136-L166) | [匹配和改写预览](frontend/tests/style-match.cjs) |
| [核对改写稿](https://qjia0033-dev.github.io/newsroom-ai-portfolio/demo/#desk) | [核对数字和日期](backend/app/fact_check.py#L80-L112) | [五轮改写记录](docs/bmi/evaluation-report.md) |

[两人同时审稿](https://github.com/qjia0033-dev/newsroom-ai-portfolio/blob/main/ENGINEERING.md)　·　[超时后从断点继续](https://qjia0033-dev.github.io/newsroom-ai-portfolio/#replay)　·　[选稿计时](https://qjia0033-dev.github.io/newsroom-ai-portfolio/trial/)

[对比同一篇稿的三种写法](https://qjia0033-dev.github.io/newsroom-ai-portfolio/demo/#write/compare)，或[粘贴自己的来稿](https://qjia0033-dev.github.io/newsroom-ai-portfolio/demo/#write/paste)，按匹配的范文手动改稿、送审和下载。[查看端到端测试](frontend/tests/editor-flow.cjs)

公开页面使用示例初稿，能在本机匹配范文、编辑、核对数字并导出。工程版可连接新闻源与模型。

## 查看作品集与运行工作台

需要 Python 3.11+、Node.js 20+。在仓库根目录安装依赖。

```bash
scripts/setup.sh
```

在 `backend/.env` 填写 `DEEPSEEK_API_KEY`，启动后打开 [localhost:5173](http://localhost:5173)。

```bash
scripts/dev.sh
```

只看演示可在 `frontend` 目录执行 `npm run build:demo`，打开 `dist-demo/index.html`。[构建作品集和计时页](site/README.md)

也可以[用 Docker Compose 启动](docs/bmi/deployment-guide.md)，在本机一起运行工作台、API 和 PostgreSQL。

## 如何复测

在仓库根目录执行 `scripts/test.sh`。要复现双窗口审批，在安装依赖后运行下列命令。

```bash
npm --prefix frontend run install:ui
RUN_UI=1 scripts/test.sh
```

已有 Chromium 可用 `BROWSER_EXECUTABLE` 指定路径。测试脚本默认使用 `backend/.venv/bin/python`，也可以通过 `PYTHON` 指定解释器。

<details>
<summary>工程资料与试用手册</summary>

- [项目背景与原刊索引](docs/bmi/business-context.md) · [Make.com 原型与工程版](docs/bmi/make-vs-langgraph.md)
- [架构](docs/bmi/architecture.md) · [工作流代码](backend/app/agents/editorial_graph.py#L404-L424) · [部署配置](docs/bmi/deployment-guide.md)
- [使用手册](docs/bmi/user-manual.md) · [演示步骤](docs/bmi/demo-runbook.md) · [界面验收](docs/bmi/desk-ui.md)
- [原始测试记录](evaluation/results) · [编辑试用方案](docs/bmi/editor-pilot.md) · [汇总选稿结果](evaluation/editor_trial.py)

</details>
