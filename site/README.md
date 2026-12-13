# 江倩的 FDE 作品集

[中文版演示](https://qjia0033-dev.github.io/newsroom-ai-portfolio/demo/) · [在线浏览](https://qjia0033-dev.github.io/newsroom-ai-portfolio/) · [演示稿](https://qjia0033-dev.github.io/newsroom-ai-portfolio/Newsroom-AI.pdf)

浏览器打开 `index.html` 即可预览。运行 `npm run build` 生成独立文件 `dist/index.html`。截图、样式和交互都内嵌在网页中，审稿练习、故障回放和实验图表可离线使用。访问原刊、GitHub 介绍、演示稿与线上中文工作台需要联网。

在 `frontend` 目录运行 `npm run build:demo`，浏览器打开 `dist-demo/index.html` 就能离线操作。演示构建只使用本页内存和预设样例，可单独将该文件部署为作品集的 `demo/index.html`。实际工作台运行 `npm run build`，保留登录、模型、采集和发布功能。

封面和审稿台的配图均为 AI 生成的示意图。编辑林悦、来稿与预设初稿均为虚构，文章库、原文对照和审稿台的截图来自本地演示版，原刊选读来自正式版。标题纠错为预设案例。互动题中的错句为演示另写，故障回放复现[模拟超时测试](../backend/tests/test_workflow.py)。[五轮实验](../docs/bmi/evaluation-report.md)使用本地工作台调用真实模型，网页展示汇总数据。

独立作品集仓库只收录面向访客的成品，工程源码及历史留在本仓库。
