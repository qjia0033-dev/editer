# 江倩的 FDE 作品集

[作品集](https://qjia0033-dev.github.io/newsroom-ai-portfolio/) · [筛选器](https://qjia0033-dev.github.io/newsroom-ai-portfolio/demo/#filter) · [选稿计时](https://qjia0033-dev.github.io/newsroom-ai-portfolio/trial/) · [审稿台](https://qjia0033-dev.github.io/newsroom-ai-portfolio/demo/) · [PDF](https://qjia0033-dev.github.io/newsroom-ai-portfolio/Newsroom-AI.pdf)

## 构建

在仓库根目录运行 `scripts/setup.sh` 安装依赖。在 `frontend` 运行 `npm run build:demo` 和 `npm run build:trial`，然后在 `site` 运行 `npm run build`。

| 构建文件 | 公开站点位置 | 内容 |
| --- | --- | --- |
| `site/dist/index.html` | `index.html` | 作品集、审稿练习、实测结果和故障回放 |
| `frontend/dist-demo/index.html` | `demo/index.html` | 中文演示，添加 `#filter` 直接打开文章库中的筛选结果 |
| `frontend/trial/dist/index.html` | `trial/index.html` | 在本机计时，支持下载两轮匿名记录 |
| `docs/Newsroom-AI-Portfolio.pdf` | `Newsroom-AI.pdf` | 五页横版求职作品集 |

三个页面均可单独离线打开。跳转线上链接需要联网。打印文案在 `site/index.html` 的 `print-case` 中，排版使用 `site/print.css`。使用 Chromium 导出 PDF 时，等待页面图片加载完成，启用背景图形和 CSS 页面尺寸。网站源码和工程源码都在此仓库，[独立作品集](https://github.com/qjia0033-dev/newsroom-ai-portfolio)只部署面向访客的文件。

## 数据与验证

来稿、演示编辑林悦与预设建议均为虚构，配图为 AI 生成。文章库和审稿台截图来自工作台演示。风格库截图取自工程版，双窗口截屏来自本地模拟测试。线上演示不对外发稿。试用页与文章库共用[筛选规则](../frontend/src/libraryFilter.js)，不会自动上传结果。

[五轮实测](../docs/bmi/evaluation-report.md)在本机调用真实模型。[选稿试用方法](../docs/bmi/editor-pilot.md)只用于单独测量手动和筛选选稿，不把模型速度换算为工时。
