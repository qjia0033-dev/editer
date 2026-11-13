# 人话 Renhua

> **BMI 编辑部 AI 内容生产系统**：本仓库和「人话」同源，这里按 BMI 编辑部流水线来讲。客户是马来西亚中小企业媒体 BMI（SME Magazine、sme.asia），流程是采集 → 去重 → 风格样例 → 改写 → 核对 → 人工审核 → 发布。业务背景、作业原型和本仓库代码的对应关系见 [docs/bmi/business-context.md](docs/bmi/business-context.md)。下面是「人话」原有的说明。

一份素材，写成每个平台的文案。

- **25 个平台**：公众号、小红书、抖音、TikTok、Facebook、Instagram、LinkedIn、X、Shopee、Lazada、淘宝、Amazon……每个平台按自己的字数、话题和禁用词来写。
- **数字锁**：写完逐个核对素材里的数字，多出原文没有的就自动重写。
- **自动发布**：公众号、Facebook、LinkedIn、X、Threads、TikTok、抖音、Shopee、Shopify、WordPress 走官方接口；小红书扫码到手机复制发布。
- **编辑部流水线**：订阅新闻源 → 去重 → 学文风 → 改写 → 审核 → 发布。

## 目录

| 目录 | 是什么 | 技术 |
|---|---|---|
| `backend/` | 接口、平台规则、核对、发布 | Python · FastAPI |
| `frontend/` | 工作台 | React · Vite |
| `site/` | 官网 | React · Vite · Tailwind |

## 15 分钟启动

需要：Python 3.11+、Node.js 20+（`python3 --version`、`node -v` 查看），一个 DeepSeek API key（platform.deepseek.com 申请）。macOS / Linux 直接用；Windows 请在 WSL 里跑。

依次执行：

```bash
git clone https://github.com/qjia0033-dev/editer.git && cd editer
scripts/setup.sh      # 建 backend/.venv、装后端和前端依赖、生成 backend/.env（重复运行没关系）
```

打开 `backend/.env`，找到 `DEEPSEEK_API_KEY=`，在等号后面填上你的 key，保存。

```bash
scripts/dev.sh        # 后端 :8000 + 工作台 :5173 一起启动，Ctrl-C 一起停
```

浏览器打开 http://localhost:5173 就是工作台。后端是否正常：http://127.0.0.1:8000/health 返回 `"status":"ok"`。

key 是否有效：`RUN_LIVE=1 scripts/test.sh -m live`（真调一次模型；设置页的「在线」只说明填了 key，不代表 key 能用）。

dev.sh 一启动就提示「有一个服务退出了」，多半是 8000 或 5173 端口被别的程序占着：先关掉它（`lsof -i :8000` 查是谁），再重跑。

官网单独跑：`cd site && npm run dev -- --port 5188`。Docker：`docker compose up --build`（先准备好 `backend/.env`）。

## 换模型

只改 `backend/.env`，不改代码，改完重启 `scripts/dev.sh`：

- 换型号：`REWRITE_MODEL=模型名`
- 换厂商：`LLM_PROVIDER=moonshot`（Kimi，另填 `MOONSHOT_API_KEY`）；任意 OpenAI 兼容接口用 `LLM_PROVIDER=openai_compat`，再填 `REWRITE_API_BASE_URL`、`REWRITE_API_KEY`、`REWRITE_MODEL`

工作台「设置」页也能改，保存后立即生效。

## 测试

```bash
scripts/test.sh                   # 后端 pytest + 工作台构建；不联网、不调模型，数据只写临时目录
scripts/test.sh -k publish        # 参数原样传给 pytest
RUN_LIVE=1 scripts/test.sh -m live   # 用 .env 里的 key 真调一次模型
```

三份老的自检脚本仍可单独跑：`cd backend && .venv/bin/python tests/test_offline.py`（还有 `test_platforms.py`、`test_publish.py`）。

各平台规则和出处见 `backend/PLATFORMS.md`；接口说明和发布前要准备的授权见 `backend/README.md`。
