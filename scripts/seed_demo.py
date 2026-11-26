"""演示前准备：往本机风格库里放几篇「编辑部范文」。

    backend/.venv/bin/python scripts/seed_demo.py --corpus evaluation/data/corpus.jsonl

此脚本复现历史演示，从本机其他媒体的英文财经新闻中选取范文，写入 house-style 风格库。
BMI 公开原刊的出处与结构观察在工作台「风格库」页单列。演示用来稿可在「新闻源」页采集。

要在后端没启动的时候跑（后端开着会用内存里的风格库覆盖这次写入）。重复运行不会重复导入。
"""
from __future__ import annotations

import argparse
import json
import os
import random
import socket
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"


def _port_busy(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.3)
        return s.connect_ex(("127.0.0.1", port)) == 0


def main() -> int:
    ap = argparse.ArgumentParser(description="往本机风格库里放几篇编辑部范文")
    ap.add_argument("--corpus", default=str(ROOT / "evaluation" / "data" / "corpus.jsonl"))
    ap.add_argument("--n", type=int, default=6, help="放几篇（默认 6）")
    ap.add_argument("--library", default="house-style")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--outlets", default="Malay Mail,Free Malaysia Today,The Sun,Business Today",
                    help="只从这些媒体里挑（逗号分隔）")
    args = ap.parse_args()

    if _port_busy(8000):
        sys.exit("后端正在 8000 端口运行，先停掉（Ctrl-C 掉 scripts/dev.sh）再跑这个脚本")
    corpus = Path(args.corpus).expanduser()
    if not corpus.exists():
        sys.exit(f"找不到语料：{corpus}（先跑 evaluation/build_corpus.py，或用 --corpus 指定）")

    outlets = {o.strip() for o in args.outlets.split(",") if o.strip()}
    rows = []
    for line in corpus.open(encoding="utf-8"):
        d = json.loads(line)
        words = len((d.get("text") or "").split())
        if (d.get("language") == "en" and d.get("text_kind") == "full" and 250 <= words <= 900
                and d.get("outlet") in outlets):
            rows.append(d)
    rows.sort(key=lambda d: d["id"])
    random.Random(args.seed).shuffle(rows)
    picked = rows[:args.n]

    sys.path.insert(0, str(BACKEND))
    os.chdir(BACKEND)
    from app import state  # noqa: E402
    from app.models import Article  # noqa: E402

    existing = {d.get("url") for d in state.style_store.list_documents()}
    fresh = [d for d in picked if d.get("url") not in existing]
    articles = [Article(id="style-" + d["id"], title=d.get("title", ""), url=d.get("url", ""), source=args.library,
                        published_at=d.get("published_at"), summary=d["text"][:300], full_text=d["text"],
                        chunks=[d["text"][i:i + 800] for i in range(0, len(d["text"]), 700)]) for d in fresh]
    if articles:
        state.style_store.add_articles(articles)
    print(f"风格库 {args.library}：新放入 {len(articles)} 篇，跳过已有 {len(picked) - len(fresh)} 篇")
    for d in picked:
        print(f"  - {d.get('outlet', '')}: {d.get('title', '')[:80]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
