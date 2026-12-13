#!/usr/bin/env bash
# 全部测试：后端 pytest（不联网、不调模型）+ 工作台和作品集构建。参数原样传给 pytest，如 scripts/test.sh -k publish
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

[ -x "$ROOT/backend/.venv/bin/python" ] || { echo "✗ 还没装好，先运行 scripts/setup.sh" >&2; exit 1; }

echo "==> 后端 pytest"
(cd "$ROOT/backend" && .venv/bin/python -m pytest "$@")

echo
echo "==> 工作台构建"
(cd "$ROOT/frontend" && npm run build && npm run build:demo && node --test tests/demo.test.mjs)

echo
echo "==> 作品集构建"
(cd "$ROOT/site" && npm run build)

echo "✓ 全部通过"
