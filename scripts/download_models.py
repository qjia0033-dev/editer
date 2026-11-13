"""显式下载稠密向量 / 重排模型到 backend/data/models（服务默认 EMBED_LOCAL_ONLY=1，请求里绝不下载）。

    backend/.venv/bin/pip install -r backend/requirements-retrieval.txt   # 先装 fastembed
    backend/.venv/bin/python scripts/download_models.py                  # 下 .env 里的 EMBED_MODEL
    backend/.venv/bin/python scripts/download_models.py --rerank         # 再加 RERANK_MODEL
    backend/.venv/bin/python scripts/download_models.py --eval           # 评测用到的全部模型
    backend/.venv/bin/python scripts/download_models.py --embed BAAI/bge-small-en-v1.5

评测脚本和服务共用这个目录（EMBED_MODEL_DIR，默认 backend/data/models）：
下了模型不会改变服务行为——hash 模式不加载它们，dense / hybrid / 重排才会用。
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent / "backend"
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(BACKEND.parent / "evaluation"))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="下载稠密向量 / 重排模型（只在你明确运行时联网）")
    ap.add_argument("--embed", action="append", default=[], help="向量模型名（可重复）")
    ap.add_argument("--rerank-model", action="append", default=[], help="重排模型名（可重复）")
    ap.add_argument("--rerank", action="store_true", help="加上 .env 里的 RERANK_MODEL")
    ap.add_argument("--eval", action="store_true", help="加上评测用到的全部模型")
    args = ap.parse_args(argv)

    os.chdir(BACKEND)  # EMBED_MODEL_DIR 默认是相对 backend/ 的 data/models
    from app.config import settings  # noqa: F401  加载 .env
    from app.retrieval import config as rconfig
    from app.retrieval.dense import _register_custom, silence_fastembed_logs

    try:
        from fastembed import TextEmbedding
        from fastembed.rerank.cross_encoder import TextCrossEncoder
    except ImportError:
        print("✗ 没装 fastembed：backend/.venv/bin/pip install -r backend/requirements-retrieval.txt", file=sys.stderr)
        return 2
    silence_fastembed_logs()
    cfg = rconfig.load()
    embeds = list(args.embed) or ([] if (args.rerank_model or args.rerank) and not args.eval else [cfg.embed_model])
    reranks = list(args.rerank_model) + ([cfg.rerank_model] if args.rerank else [])
    if args.eval:
        import evallib as E
        embeds += [name for _, name, _ in E.EMBED_MODELS]
        reranks += [name for _, name, _ in E.RERANK_MODELS]
    os.makedirs(cfg.embed_model_dir, exist_ok=True)
    failed = 0
    for name in dict.fromkeys(embeds):
        try:
            _register_custom(TextEmbedding, name)
            TextEmbedding(name, cache_dir=cfg.embed_model_dir)
            print(f"✓ 向量模型 {name}")
        except Exception as e:
            failed += 1
            print(f"✗ 向量模型 {name}：{e}", file=sys.stderr)
    for name in dict.fromkeys(reranks):
        try:
            TextCrossEncoder(name, cache_dir=cfg.embed_model_dir)
            print(f"✓ 重排模型 {name}")
        except Exception as e:
            failed += 1
            print(f"✗ 重排模型 {name}：{e}", file=sys.stderr)
    print(f"模型目录：{os.path.abspath(cfg.embed_model_dir)}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
