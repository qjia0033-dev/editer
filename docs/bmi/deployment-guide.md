# 部署手册

[在线试改一篇](https://qjia0033-dev.github.io/newsroom-ai-portfolio/demo/#write)无需安装。要连接模型或复测审核权限，可在本机启动完整工作台。

本文命令从仓库根目录开始，在 Bash 或 zsh 中执行。

| | 本机开发 | Docker Compose |
|---|---|---|
| 用途 | 一个人在自己电脑上用、改代码 | 编辑部多人用 |
| 数据库 | SQLite 文件 | PostgreSQL 16 |
| 登录 | 不用（`AUTH_MODE=off`） | 要登录，分编辑 / 审稿人 / 管理员 |
| 前端 | Vite 开发服务器 :5173 | nginx :8080 |

[架构图](architecture.md) · [从选稿到签发](demo-runbook.md) · [测试记录](evaluation-report.md)

## 仅演示审稿流程

[在线演示](https://qjia0033-dev.github.io/newsroom-ai-portfolio/demo/)默认打开改写台。[直接审家具店标题](https://qjia0033-dev.github.io/newsroom-ai-portfolio/demo/#desk)可跳到审稿台。演示使用示例来稿，无需后端或密钥。自行构建时在仓库根目录执行下列命令。

```bash
(cd frontend && npm ci && npm run build:demo)
```

用浏览器打开 `frontend/dist-demo/index.html` 进入改写台。在地址末尾加 `#desk` 并回车，即可检查家具店的标题。刷新会重置本页操作。正式工作台在 `frontend` 下运行 `npm run build`，生成 `dist/`。

## 一、本机开发

安装 Python 3.11+ 和 Node.js 20+。调用真实模型时需要模型密钥。

```bash
scripts/setup.sh      # 建 backend/.venv、装依赖、生成 backend/.env
```

`scripts/test.sh` 可运行离线测试。需要实际改写时，在 `backend/.env` 的 `DEEPSEEK_API_KEY=` 后填入自己的密钥。

```bash
scripts/dev.sh        # 后端 :8000 + 工作台 :5173
```

浏览器打开 `http://localhost:5173`，默认进入「改写台」。工作台默认中文，点右上角「EN」可切换英文。

第一次使用时，在「来源管理」添加 RSS 或选已有来源。可先[绑定默认风格](user-manual.md#给来源绑定风格)，再点「采集」。在「文章库」筛选来稿，点「设置改写」。确认写作要求和风格后点「生成初稿」。也可以[粘贴来稿](demo-runbook.md#从新闻邮件开始)。

- 编辑部数据库是 `backend/data/editorial.sqlite3`，第一次启动会自动建表。
- 不用登录：所有请求都当成本机管理员 `local`，审计日志里记的也是 `local`。
- 本机开发环境默认只接受来自本机的请求。

### 本机用 PostgreSQL

```bash
backend/.venv/bin/pip install -r backend/requirements-postgres.txt
```

在 `backend/.env` 里填 `DATABASE_URL=postgresql://用户:密码@127.0.0.1:5432/库名`，重启即可，表会自动建。

### 本机打开登录

在 `backend/.env` 里修改已有配置项。下方密码字段需替换成自己的密码。

```
AUTH_MODE=on
AUTH_BOOTSTRAP_ADMIN=admin
AUTH_BOOTSTRAP_PASSWORD=至少10位的密码
```

空账号库首次启动时会创建管理员。其他账号见下文「账号管理」。

## 二、Docker Compose

需要 Docker（Docker Desktop 或 Linux 上的 Docker Engine + Compose v2.24 以上）。

### 1. 准备两份配置

```bash
cp -n .env.compose.example .env
cp -n backend/.env.example backend/.env
```

已有文件保留原值。根目录 `.env` 提供 Compose 运行参数。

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

浏览器打开 `http://127.0.0.1:8080`，用初始管理员账号登录。若改了 `WEB_PORT`，请用设置的端口。

### 3. 服务说明

| 服务 | 镜像 | 端口 | 说明 |
|---|---|---|---|
| `db` | `postgres:16-alpine` | 不对外 | 工作流状态、LangGraph 检查点、审计日志、账号 |
| `api` | 本仓库 `Dockerfile` 的 `api` 目标 | 不对外 | FastAPI + LangGraph，非 root 用户运行，带健康检查 |
| `web` | 本仓库 `Dockerfile` 的 `web` 目标 | `127.0.0.1:8080` | nginx 托管工作台。找不到静态文件的请求转给 `api` |

数据卷：

| 卷 | 存什么 |
|---|---|
| `pgdata` | PostgreSQL 数据 |
| `appdata` | 文章库、草稿库、风格库（JSON 文件） |
| `config` | 新闻源配置 `clients.yaml` |
| `exports` | 审核通过后导出的 CSV / JSON |

默认端口只对本机开放。`appdata` 还包含发布账号配置，备份需按敏感数据保管。

### 4. 账号管理

在终端创建编辑和审稿人账号，按提示分别输入密码。

```bash
docker compose exec api python -m app.cli create-user lin editor
docker compose exec api python -m app.cli create-user rita reviewer
docker compose exec api python -m app.cli list-users
```

停用账号用 `disable-user`，恢复用 `enable-user`，后接用户名。停用会结束现有会话。

使用本机 Python 环境时，可在 `backend` 目录用 `.venv/bin/python -m app.cli` 加上相同的子命令。

| 角色 | 能做什么 |
|---|---|
| `editor` 编辑 | 采集、选文、改写、开始流程、重复确认 |
| `reviewer` 审稿人 | 编辑能做的，加上审核通过 / 退回、发布、导出 |
| `admin` 管理员 | 审稿人能做的，加上改设置、配发布账号、管账号、看审计日志 |

本机开发时（`AUTH_MODE=off`）不分角色。

### 5. 审计日志

管理员可访问 `GET /audit`。每条记谁、什么角色、哪个接口、结果码、请求 ID。不记请求内容，所以稿子正文和密钥不会进审计表。登录成功和失败都会记。

### 6. 升级

```bash
git pull
docker compose up -d --build
```

表结构在启动时按需创建，数据卷保留。

### 7. 备份

```bash
umask 077
docker compose exec -T db pg_dump -U editer editer > "../editer-db-$(date +%Y%m%d-%H%M%S).sql"
docker compose exec -T api tar czf - -C /app data config exports > "../editer-files-$(date +%Y%m%d-%H%M%S).tgz"
```

在没有写入操作时执行。备份位于仓库上一级目录，分别包含 PostgreSQL 数据和应用数据、新闻源配置、导出文件。环境配置需单独保管。

### 8. 停止和清理

```bash
docker compose down
```

普通停机保留数据卷。只有确认要永久删除数据库、文章、草稿、配置和导出文件时才使用 `docker compose down -v`。

## 三、出问题时

| 现象 | 看哪里 |
|---|---|
| 打开 8080 是空白页或 502 | `docker compose ps`，`api` 不是 healthy 就看 `docker compose logs api` |
| `/health` 返回 `"status":"degraded"` | 数据库连不上，看 `docker compose logs db` |
| 登录后马上又让登录 | 会话过期（默认 12 小时），或账号被停用 |
| 流程停在「失败，等处理」 | 在「流程暂停」中查看原因，修复后点「从断点重试」，前面做完的步骤不会重做 |
| 流程停在「被打断，等处理」 | 服务重启时这条流程正在跑。点「从断点重试」 |
| 发 WordPress 报「只发审核通过的稿子」 | 官网只能发审核通过的草稿，在改写台生成初稿前选择「发到 WordPress」，再由审稿人确认 |

每个响应都带 `X-Request-ID`，日志是一行一条 JSON，用这个 ID 能把一次请求的所有日志找出来：

```bash
docker compose logs api | grep 请求ID
```

## 四、验证记录

2026 年 11 月 13 日，在 macOS 的 Docker Desktop 上验证了本机部署。测试模型返回固定 JSON，WordPress 使用模拟接口。

- 三个服务都起来了，`/health` 返回 `"database_kind":"postgres"`。
- 镜像里没有 `.env`、`.venv`、`backend/data`，`api` 以非 root 用户运行。
- 不登录调接口返回 401。编辑点审核通过返回 403，审稿人可以。编辑看审计日志返回 403，管理员可以。
- 编辑开始一条流程（注入 1 次模型超时）→ 自动重试 1 次 → 停在人工审核 → 审稿人通过 → 结束，状态「审核通过」。
- PostgreSQL 里有对应的运行记录、节点事件、LangGraph 检查点和审计记录。

[应用配置](../../backend/.env.example) · [Compose 配置](../../docker-compose.yml) · [返回项目](../../README.md)
