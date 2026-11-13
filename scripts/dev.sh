#!/usr/bin/env bash
# 开发模式：后端 http://127.0.0.1:8000 + 工作台 http://localhost:5173 一起跑，Ctrl-C 两个一起停。
set -uo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BACKEND="$ROOT/backend"

[ -x "$BACKEND/.venv/bin/python" ] || { echo "✗ 还没装好，先运行 scripts/setup.sh" >&2; exit 1; }
[ -d "$ROOT/frontend/node_modules" ] || { echo "✗ 前端依赖没装，先运行 scripts/setup.sh" >&2; exit 1; }
[ -f "$BACKEND/.env" ] || echo "! 没有 backend/.env，写作模型不可用（运行 scripts/setup.sh 会生成）"

# 每个子进程单独一个进程组，停的时候连同它们的子进程一起停
set -m
(cd "$BACKEND" && exec .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload --reload-dir app) &
API_PID=$!
(cd "$ROOT/frontend" && exec npm run dev -- --port 5173 --strictPort) &
WEB_PID=$!
# 关掉作业控制：后面的 sleep 留在脚本自己的进程组，Ctrl-C 才会送到脚本、触发下面的 trap
set +m

cleanup() {
  trap - INT TERM EXIT
  kill -TERM -"$API_PID" -"$WEB_PID" 2>/dev/null
  wait 2>/dev/null
  echo
  echo "已停止"
}
trap cleanup EXIT
trap 'cleanup; exit 0' INT TERM

echo "后端  http://127.0.0.1:8000   工作台  http://localhost:5173   （Ctrl-C 停止）"
# 任意一个退出（比如端口被占），另一个也停掉
while kill -0 "$API_PID" 2>/dev/null && kill -0 "$WEB_PID" 2>/dev/null; do
  sleep 1
done
echo "! 有一个服务退出了，另一个也一起停" >&2
exit 1
