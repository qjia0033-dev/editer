# 部署手册

正式版有两种跑法。

| | 本机开发 | Docker Compose |
|---|---|---|
| 用途 | 一个人在自己电脑上用、改代码 | 编辑部多人用 |
| 数据库 | SQLite 文件 | PostgreSQL 16 |
| 登录 | 不用（`AUTH_MODE=off`） | 要登录，分编辑 / 审稿人 / 管理员 |
| 前端 | Vite 开发服务器 :5173 | nginx :8080 |

架构见 [architecture.md](architecture.md)。

## 仅演示审稿流程

[公开中文演示](https://qjia0033-dev.github.io/newsroom-ai-portfolio/demo/)使用预设来稿，无需后端、模型密钥或登录。若要自行构建，在仓库根目录执行以下命令。

```bash
cd frontend
npm ci
npm run build:demo
```

用浏览器打开 `dist-demo/index.html`。刷新会清除本页操作，不会向网站发稿。正式工作台仍使用 `npm run build` 生成的 `dist/`。

## 一、本机开发

需要 Python 3.11+、Node.js 20+，以及一个 DeepSeek API key。

```bash
scripts/setup.sh      # 建 backend/.venv、装依赖、生成 backend/.env
```

打开 `backend/.env`，在 `DEEPSEEK_API_KEY=` 后面填上 key。

```bash
scripts/dev.sh        # 后端 :8000 + 工作台 :5173
```

浏览器打开 http://localhost:5173 ，进入「审稿台」，默认中文。点右上角头像可切换英文。

第一次用：先在「来源管理」点「全部采集」，在「文章库」选稿后点「送到审稿台」。风格库可以用 `scripts/seed_demo.py` 放几篇范文（后端停着的时候跑）。录演示视频的完整步骤见 [demo-runbook.md](demo-runbook.md)。

- 编辑部数据库是 `backend/data/editorial.sqlite3`，第一次启动会自动建表。
- 不用登录：所有请求都当成本机管理员 `local`，审计日志里记的也是 `local`。
- 本机开发环境默认只接受来自本机的请求。

### 本机用 PostgreSQL

```bash
backend/.venv/bin/pip install -r backend/requirements-postgres.txt
```

在 `backend/.env` 里填 `DATABASE_URL=postgresql://用户:密码@127.0.0.1:5432/库名`，重启即可，表会自动建。

### 本机打开登录

在 `backend/.env` 里设：

```
AUTH_MODE=on
AUTH_BOOTSTRAP_ADMIN=admin
AUTH_BOOTSTRAP_PASSWORD=至少10位的密码
```

重启后用这个管理员登录。其他账号见下面「账号管理」。

## 二、Docker Compose

需要 Docker（Docker Desktop 或 Linux 上的 Docker Engine + Compose v2.24 以上）。

### 1. 准备两份配置

```bash
cp .env.compose.example .env
cp backend/.env.example backend/.env
```

根目录 `.env`（给 Compose 用）：

| 变量 | 填什么 |
|---|---|
| `POSTGRES_PASSWORD` | 数据库密码。用 `openssl rand -hex 24` 生成，只含字母数字，不用转义 |
| `ADMIN_USERNAME` / `ADMIN_PASSWORD` | 第一个管理员。密码至少 10 位 |
| `WEB_PORT` | 工作台端口，默认 8080 |

`backend/.env`（给后端用）：至少填模型 key（`DEEPSEEK_API_KEY`）。数据库和登录相关的变量由 `docker-compose.yml` 设置，这里不用填。

两份 `.env` 都在 `.gitignore` 里，也在 `.dockerignore` 里，不会进仓库，也不会打进镜像。

### 2. 启动

```bash
docker compose up -d --build
```

三个服务按顺序起：`db`（PostgreSQL）健康了才起 `api`，`api` 健康了才起 `web`。

```bash
docker compose ps        # 三个都应该是 healthy / running
```

浏览器打开 http://127.0.0.1:8080 ，用 `.env` 里的管理员登录。

### 3. 服务说明

| 服务 | 镜像 | 端口 | 说明 |
|---|---|---|---|
| `db` | `postgres:16-alpine` | 不对外 | 工作流状态、LangGraph 检查点、审计日志、账号 |
| `api` | 本仓库 `Dockerfile` 的 `api` 目标 | 不对外 | FastAPI + LangGraph，非 root 用户运行，带健康检查 |
| `web` | 本仓库 `Dockerfile` 的 `web` 目标 | `127.0.0.1:8080` | nginx 托管工作台；找不到静态文件的请求转给 `api` |

数据卷：

| 卷 | 存什么 |
|---|---|
| `pgdata` | PostgreSQL 数据 |
| `appdata` | 文章库、草稿库、风格库（JSON 文件） |
| `config` | 新闻源配置 `clients.yaml` |
| `exports` | 审核通过后导出的 CSV / JSON |

端口默认只对本机开放。要让局域网访问，把 `docker-compose.yml` 里 `web` 的端口改成 `"8080:80"`。

### 4. 账号管理

工作台里还没有账号管理页，用命令行：

```bash
docker compose exec api python -m app.cli create-user rita reviewer   # 会提示输入密码
docker compose exec api python -m app.cli list-users
docker compose exec api python -m app.cli disable-user rita           # 停用后立刻退出登录
```

角色：

| 角色 | 能做什么 |
|---|---|
| `editor` 编辑 | 采集、选文、改写、开始流程、重复确认 |
| `reviewer` 审稿人 | 编辑能做的，加上审核通过 / 退回、发布、导出 |
| `admin` 管理员 | 审稿人能做的，加上改设置、配发布账号、管账号、看审计日志 |

本机开发时（`AUTH_MODE=off`）不分角色。

### 5. 审计日志

管理员可以看：`GET /audit`。每条记谁、什么角色、哪个接口、结果码、请求 ID。不记请求内容，所以稿子正文和密钥不会进审计表。登录成功和失败都会记。

### 6. 升级

```bash
git pull
docker compose up -d --build
```

表结构在启动时按需创建，数据卷保留。

### 7. 备份

```bash
docker compose exec db pg_dump -U editer editer > backup-$(date +%F).sql
docker run --rm -v editer_appdata:/d -v "$PWD":/b alpine tar czf /b/appdata-$(date +%F).tgz -C /d .
```

卷名前缀是 Compose 项目名，默认是目录名（这里是 `editer`）。用 `docker volume ls` 确认。

### 8. 停止和清理

```bash
docker compose down        # 停止，数据保留
docker compose down -v     # 停止并删除所有数据卷（数据库、草稿都会删掉）
```

## 三、出问题时

| 现象 | 看哪里 |
|---|---|
| 打开 8080 是空白页或 502 | `docker compose ps`，`api` 不是 healthy 就看 `docker compose logs api` |
| `/health` 返回 `"status":"degraded"` | 数据库连不上，看 `docker compose logs db` |
| 登录后马上又让登录 | 会话过期（默认 12 小时），或账号被停用 |
| 流程停在「失败，等处理」 | 详情页红框里是原因；修好原因后点「从断点重试」，前面做完的步骤不会重做 |
| 流程停在「被打断，等处理」 | 服务重启时这条流程正在跑；点「从断点重试」 |
| 发 WordPress 报「只发审核通过的稿子」 | 官网只能发审核通过的草稿，在审稿台开始流程时选择「发到 WordPress」，再由审稿人确认 |

每个响应都带 `X-Request-ID`，日志是一行一条 JSON，用这个 ID 能把一次请求的所有日志找出来：

```bash
docker compose logs api | grep 请求ID
```

## 四、验证记录

2026-11-13 在 macOS + Docker Desktop 上按上面步骤跑过一遍。模型指向本机的假模型（只回固定 JSON，没有真的调用 DeepSeek）。结果：

- 三个服务都起来了，`/health` 返回 `"database_kind":"postgres"`。
- 镜像里没有 `.env`、`.venv`、`backend/data`，`api` 以非 root 用户运行。
- 不登录调接口返回 401；编辑点审核通过返回 403，审稿人可以；编辑看审计日志返回 403，管理员可以。
- 编辑开始一条流程（注入 1 次模型超时）→ 自动重试 1 次 → 停在人工审核 → 审稿人通过 → 结束，状态「审核通过」。
- PostgreSQL 里有对应的运行记录、节点事件、LangGraph 检查点和审计记录。

没有部署到公网服务器，没有接真实的 WordPress。
