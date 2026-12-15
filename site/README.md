# 江倩的 FDE 作品集

[两件作品](https://qjia0033-dev.github.io/newsroom-ai-portfolio/projects/) · [项目介绍](https://qjia0033-dev.github.io/newsroom-ai-portfolio/#case) · [作品集](https://qjia0033-dev.github.io/newsroom-ai-portfolio/) · [筛选器](https://qjia0033-dev.github.io/newsroom-ai-portfolio/demo/#filter) · [选稿计时](https://qjia0033-dev.github.io/newsroom-ai-portfolio/trial/) · [改写台](https://qjia0033-dev.github.io/newsroom-ai-portfolio/demo/#write) · [审稿台](https://qjia0033-dev.github.io/newsroom-ai-portfolio/demo/#desk) · [PDF](https://qjia0033-dev.github.io/newsroom-ai-portfolio/Newsroom-AI.pdf)

## 构建

在仓库根目录运行 `scripts/setup.sh` 安装依赖。在 `frontend` 运行 `npm run build:demo` 和 `npm run build:trial`，然后在 `site` 运行 `npm run build`。

| 构建文件 | 公开站点位置 | 内容 |
| --- | --- | --- |
| `site/dist/projects/index.html` | `projects/index.html` | Newsroom AI 与 JobAtlas 入口，直接链接两边的项目介绍和试用页 |
| `site/dist/web/` | 网站根目录 | 网页和 `assets/` 图片，首屏可独立加载 |
| `site/dist/index.html` | 本地单文件 | 可翻页的改写样稿、工作台、审稿练习、实测结果和故障回放 |
| `frontend/dist-demo/index.html` | `demo/index.html` | 打开改写台。`#write/compare` 对比三版，`#write/paste` 粘贴来稿，`#sources` 来源绑定，`#filter` 筛选，`#voice` 风格匹配，`#desk` 审稿 |
| `frontend/trial/dist/index.html` | `trial/index.html` | 在本机计时，支持下载两轮匿名记录 |
| `docs/Newsroom-AI-Portfolio.pdf` | `Newsroom-AI.pdf` | 五页横版求职作品集 |

四个页面均可单独离线打开。跳转线上链接需要联网。打印文案在 `site/index.html` 的 `print-case` 中，排版使用 `site/print.css`。使用 Chromium 导出 PDF 时，等待页面图片加载完成，启用背景图形和 CSS 页面尺寸。网站源码和工程源码都在此仓库，[独立作品集](https://github.com/qjia0033-dev/newsroom-ai-portfolio)只部署面向访客的文件。

## 交互封面

封面用同一家媒体的两篇来稿演示风格沿用。书店夜读稿会依次展示快讯、商业报道和问答，再翻到维修稿的问答版。可以暂停、手动选风格或换稿。系统开启「减少动态效果」时只显示静态封面，仍可点选。

展开「对照范文」可以看到原文、实际匹配的范文和示例初稿。勾选的两个内容选项会通过链接片段中的 `keep` 传给改写台，不包含任何文章正文。

点击报纸或「进入改写台」会带上当前稿件和风格。书店稿使用 `#write`、`#write/business`、`#write/faq`，维修稿使用 `#write/repair/brief`、`#write/repair/business`、`#write/repair/faq`，后者在本次演示中为槟城商业通讯设置相应的默认风格。

在 `site` 下可用 `npm run dev` 构建后本地预览，打开 `/projects/` 查看作品集总览。`#case` 打开项目介绍，`#versions`、`#replay` 等链接会自动展开相应的练习。

构建上述页面并在 `frontend` 下运行 `npm run install:ui` 安装浏览器。执行 `node tests/portfolio.cjs` 可检查自动翻页、减少动态效果、三种屏幕宽度和六个改写入口。

## 数据与验证

演示包含样例 RSS 来稿、范文和三种写法。风格匹配在浏览器内计算相似度，改写预览由所选风格和内容选项组合。添加自己的来稿可匹配范文、手改、审稿和导出。页面刷新后清空，已下载的文件保留。工程版可连接真实 RSS 和模型。配图为 AI 生成。文章库和审稿台截图来自工作台演示。风格库截图也来自演示版，双窗口截屏来自本地模拟测试。线上演示不对外发稿。试用页与文章库共用[筛选规则](../frontend/src/libraryFilter.js)，不会自动上传结果。

[五轮实测](../docs/bmi/evaluation-report.md)在本机调用真实模型。[选稿试用方法](../docs/bmi/editor-pilot.md)只用于单独测量手动和筛选选稿，不把模型速度换算为工时。

## 求职作品集

[两个项目](https://qjia0033-dev.github.io/newsroom-ai-portfolio/projects/)包括 [AI 产品经理案例](https://qjia0033-dev.github.io/newsroom-ai-portfolio/projects/#pm)、[FDE 案例](https://qjia0033-dev.github.io/newsroom-ai-portfolio/projects/#fde) 和[简历匹配练习](https://qjia0033-dev.github.io/newsroom-ai-portfolio/projects/#check)。前两页可下载单页 PDF。练习取自 JobAtlas 公开评测的 32 道原题，先判断旧版推荐，再对照新版与原文。

主页的操作视频在访客点播放时加载。视频、投递版 PDF 和独立演示部署在 [newsroom-ai-portfolio](https://github.com/qjia0033-dev/newsroom-ai-portfolio)，对应路径是 `walkthrough.mp4`、`projects/pm.pdf`、`projects/fde.pdf` 和 `demo/index.html`。编辑工作台可通过 [数字出处](https://qjia0033-dev.github.io/newsroom-ai-portfolio/demo/#figures) 直接打开。
