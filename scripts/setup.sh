#!/usr/bin/env bash
# 一次装好：后端虚拟环境和依赖、工作台和官网的 npm 依赖、backend/.env。重复运行没关系。
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BACKEND="$ROOT/backend"
VENV="$BACKEND/.venv"

say() { printf '\n==> %s\n' "$1"; }
die() { printf '\n✗ %s\n' "$1" >&2; exit 1; }

# 找 3.11 及以上的 Python；可以用 PYTHON=/path/to/python3 指定
pick_python() {
  local c
  for c in "${PYTHON:-}" python3.14 python3.13 python3.12 python3.11 python3; do
    [ -n "$c" ] || continue
    command -v "$c" >/dev/null 2>&1 || continue
    if "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' 2>/dev/null; then
      echo "$c"
      return 0
    fi
  done
  return 1
}

say "检查 Python（需要 3.11+）"
PY="$(pick_python)" || die "没找到 Python 3.11+。macOS：brew install python@3.12；Ubuntu：sudo apt install python3.12 python3.12-venv"
echo "用 $("$PY" -c 'import sys; print(sys.executable, sys.version.split()[0])')"

say "检查 Node.js（需要 20+）"
command -v node >/dev/null 2>&1 && command -v npm >/dev/null 2>&1 || die "没找到 node / npm，请先装 Node.js 20+（https://nodejs.org）"
NODE_MAJOR="$(node -p 'process.versions.node.split(".")[0]')"
[ "$NODE_MAJOR" -ge 20 ] || die "Node.js 版本太旧：$(node -v)，需要 20+"
echo "用 node $(node -v)"

say "后端虚拟环境 backend/.venv"
if [ -x "$VENV/bin/python" ] && "$VENV/bin/python" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' 2>/dev/null; then
  echo "已存在，复用"
else
  # 不存在或版本不对就（重新）建；--clear 只清虚拟环境本身
  "$PY" -m venv --clear "$VENV"
fi
"$VENV/bin/python" -m pip install --quiet --upgrade pip
"$VENV/bin/python" -m pip install --quiet -r "$BACKEND/requirements-dev.txt"
echo "后端依赖已装好"

say "前端依赖（frontend/、site/）"
# 有 lockfile 就按它原样装（npm ci）；npm 版本 / 平台不同导致 ci 拒装时退回 npm install --no-save。
# 两种都不改写仓库里的 package-lock.json，新克隆跑完 setup 不会多出改动
npm_install() {
  if [ ! -f package-lock.json ]; then
    npm install --no-audit --no-fund
  elif ! npm ci --no-audit --no-fund; then
    echo "npm ci 和本机 npm 对不上 lockfile，改用 npm install --no-save（不改 lockfile）"
    npm install --no-save --no-audit --no-fund
  fi
}
(cd "$ROOT/frontend" && npm_install)
(cd "$ROOT/site" && npm_install)

say "配置文件 backend/.env"
if [ -f "$BACKEND/.env" ]; then
  echo "已存在，不覆盖"
else
  cp "$BACKEND/.env.example" "$BACKEND/.env"
  echo "已从 .env.example 复制"
fi

if ! grep -Eq '^(DEEPSEEK_API_KEY|REWRITE_API_KEY|MOONSHOT_API_KEY)=.+' "$BACKEND/.env"; then
  printf '\n下一步：打开 backend/.env，填上 DEEPSEEK_API_KEY=你的key，然后运行 scripts/dev.sh\n'
else
  printf '\n装好了。运行 scripts/dev.sh 启动\n'
fi
