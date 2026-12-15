#!/usr/bin/env bash
# 默认运行后端离线测试、工作台双构建、演示测试和作品集构建。额外参数交给 pytest。
# 首次运行浏览器验收，在 frontend 目录先执行 npm ci，再执行 npm run install:ui。
# 已有兼容的 Chromium 可设置 BROWSER_EXECUTABLE 指向它，省略浏览器下载。
# 在仓库根目录执行 RUN_UI=1 scripts/test.sh 可一并验收，也可在 frontend 单独执行 npm run test:ui。
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

PYTHON="${PYTHON:-$ROOT/backend/.venv/bin/python}"
[ -x "$PYTHON" ] || { echo "✗ 还没装好，先运行 scripts/setup.sh" >&2; exit 1; }

echo "==> 后端 pytest"
(cd "$ROOT/backend" && "$PYTHON" -m pytest "$@")

echo
echo "==> 工作台构建"
(
  cd "$ROOT/frontend"
  npm run build
  if [[ "${RUN_UI:-0}" == "1" ]]; then
    echo "==> 浏览器验收（首次需在 frontend 执行 npm run install:ui）"
    npm run test:ui
    (cd "$ROOT/backend" && "$PYTHON" -m pytest -q tests/browser_revisions.py)
  else
    npm run build:demo
    npm run build:trial
  fi
  node --test tests/*.test.mjs
)

echo
echo "==> 计时记录校验"
(cd "$ROOT" && "$PYTHON" -m unittest discover -s evaluation/tests -p test_editor_trial.py)

echo "==> 复测范文匹配与重复新闻识别"
(cd "$ROOT" && "$PYTHON" -m unittest discover -s evaluation/tests -p test_retrieval_check.py && "$PYTHON" evaluation/retrieval_check.py --verify)

echo "==> 作品集构建"
(cd "$ROOT/site" && npm run build)

echo "✓ 全部通过"
