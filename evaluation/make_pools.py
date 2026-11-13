"""建“待标注池子”：要人来判断的文章对 / 查询-文章对，写进 evaluation/data/pools.json。

TREC 式池化：每种检索方法（hash、bm25、每个本机向量模型的 dense、hybrid、hybrid+重排）各出前几名，
取并集，按名次轮流收（每种方法的第 1 名先进，再第 2 名……），所以谁也不偏袒。
哪些方法提名了哪一条记在 proposed_by 里，标注页不显示。

三个任务：
- dup   去重：约 70 对“某种方法觉得可能是同一件事”的文章（含跨媒体、中英马跨语种），再加 15 对随机的明显不同；打乱。
- topic 主题检索：queries.json 里约 10 个编辑会打的查询，每种方法取前 8，合并后每个查询最多 10 篇。
- style 写法召回：约 6 篇范文（不同体裁的媒体各一篇），每种方法取前 4，合并后最多 7 篇，再加 1 篇随机对照。

这里只决定“标哪些”，不产生任何答案。固定随机种子，重跑结果一样。

用法：
    backend/.venv/bin/python evaluation/make_pools.py              # 真实语料
    backend/.venv/bin/python evaluation/make_pools.py --synthetic  # 合成玩具语料，只验证流程
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import evallib as E  # noqa: E402

PAIR_DEPTH = 200         # 每种方法看前多少对
XLANG_DEPTH = 30         # 跨语种单独再看前多少对（单语方法几乎提不出跨语种对）
NEIGHBOURS_FOR_RERANK = 5


def _log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def _round_robin(streams: dict[str, list], cap: int, picked: list | None = None) -> list:
    """各路按名次轮流收，收到 cap 个为止。streams: {路名: [key, ...]}（已按分数降序）。"""
    picked = list(picked or [])
    seen = set(picked)
    pointers = {name: 0 for name in streams}
    while len(picked) < cap:
        progressed = False
        for name, items in streams.items():
            if len(picked) >= cap:
                break
            p = pointers[name]
            while p < len(items) and items[p] in seen:
                p += 1
            if p < len(items):
                picked.append(items[p])
                seen.add(items[p])
                p += 1
                progressed = True
            pointers[name] = p
        if not progressed:
            break
    return picked


def _ranks(streams: dict[str, list], key) -> dict:
    out = {}
    for name, items in streams.items():
        if key in items:
            out[name] = items.index(key) + 1
    return out


# ----------------------------------------------------------------- 去重对
def dup_streams(records: list[dict], models: E.Models, methods: list[E.Method]) -> dict[str, list]:
    import numpy as np
    n = len(records)
    langs = [r.get("language") for r in records]
    cache: dict = {}
    streams: dict[str, list] = {}
    iu = np.triu_indices(n, k=1)
    matrix_methods = [m for m in methods if not m.rerank] + [E.Method("title")]
    for m in matrix_methods:
        t0 = time.perf_counter()
        s = E.pair_matrix(m, records, models, cache)
        vals = s[iu]
        order = np.argsort(-vals, kind="stable")
        top, xlang = [], []
        for idx in order:
            if vals[idx] <= 0:
                break
            i, j = int(iu[0][idx]), int(iu[1][idx])
            if len(top) < PAIR_DEPTH:
                top.append((i, j))
            if langs[i] != langs[j] and len(xlang) < XLANG_DEPTH:
                xlang.append((i, j))
            if len(top) >= PAIR_DEPTH and len(xlang) >= XLANG_DEPTH:
                break
        streams[m.name] = top
        if xlang and m.kind in ("dense", "hybrid", "hybrid-w") and _multilingual(m.model):
            streams[m.name + "@跨语种"] = xlang
        _log(f"  去重 {m.name}: {time.perf_counter() - t0:.1f}s")
    for m in methods:
        if not m.rerank:
            continue
        t0 = time.perf_counter()
        base = E.pair_matrix(E.Method("hybrid", m.model), records, models, cache)
        cand = set()
        for i in range(n):
            for j in np.argsort(-base[i], kind="stable")[:NEIGHBOURS_FOR_RERANK]:
                cand.add(tuple(sorted((i, int(j)))))
        cand = sorted(cand)
        scores = E.rerank_pairs(m.rerank, cand, records, models)
        ranked = [p for _, p in sorted(zip(scores, cand), key=lambda x: -x[0])]
        streams[m.name] = ranked[:PAIR_DEPTH]
        _log(f"  去重 {m.name}: {len(cand)} 对重排 {time.perf_counter() - t0:.1f}s")
    return streams


def _multilingual(short: str | None) -> bool:
    return any(s == short and kind == "多语" for s, _, kind in E.EMBED_MODELS) or short not in {
        s for s, _, _ in E.EMBED_MODELS}


def build_dup(records, models, methods, rng: random.Random, n_pairs: int, n_random: int) -> dict:
    streams = dup_streams(records, models, methods)
    # 跨语种那几路和普通路平等轮流收，保证跨语种的对一定有份
    picked = _round_robin(streams, n_pairs)
    in_any = set(p for items in streams.values() for p in items)
    n = len(records)
    negatives = []
    all_pairs_count = n * (n - 1) // 2
    tries = 0
    while len(negatives) < n_random and tries < 50 * max(1, n_random) and len(in_any) + len(negatives) < all_pairs_count:
        tries += 1
        i, j = sorted(rng.sample(range(n), 2))
        if (i, j) in in_any or (i, j) in negatives:
            continue
        negatives.append((i, j))
    items = []
    for (i, j) in picked:
        items.append(_dup_item(records, i, j, rng, "pooled", _ranks(streams, (i, j))))
    for (i, j) in negatives:
        items.append(_dup_item(records, i, j, rng, "random", {}))
    rng.shuffle(items)
    return {"streams": sorted(streams), "items": items}


def _dup_item(records, i, j, rng, stratum, proposed):
    a, b = records[i]["id"], records[j]["id"]
    if rng.random() < 0.5:   # 左右也打乱，免得“旧库那篇总在左边”之类的规律
        a, b = b, a
    return {"id": E.pair_id(a, b), "a": a, "b": b, "stratum": stratum, "proposed_by": proposed}


# ----------------------------------------------------------------- 查询类（主题 / 写法）
def build_topic(queries, methods, idx: E.Indexes, rng, depth: int, cap: int) -> dict:
    out = []
    for q in queries:
        streams = {m.name: idx.ranking(m, "fixed", q["text"], depth) for m in methods}
        picked = _round_robin(streams, cap)
        items = [{"id": E.item_id(q["id"], d), "doc": d, "proposed_by": _ranks(streams, d)} for d in picked]
        rng.shuffle(items)
        out.append({"id": q["id"], "text": q["text"], "lang": q.get("lang"), "items": items})
    return {"chunking": "fixed", "depth": depth, "cap": cap, "queries": out}


def pick_style_queries(records, outlets, rng, n: int) -> list[dict]:
    chosen = []
    for outlet in outlets:
        cands = [r for r in records if r.get("outlet") == outlet and r.get("text_kind") == "full"
                 and (r.get("chars") or 0) >= 1200]
        cands.sort(key=lambda r: r["id"])
        if cands:
            chosen.append(rng.choice(cands))
    # 不够 n 篇：先从还没用过的媒体补（体裁尽量不重样），再随便补
    used = {r.get("outlet") for r in chosen}
    rest = sorted([r for r in records if r not in chosen and r.get("text_kind") == "full"],
                  key=lambda r: (r.get("outlet") in used, r["id"]))
    while len(chosen) < n and rest:
        fresh = [r for r in rest if r.get("outlet") not in used] or rest
        pick = fresh[rng.randrange(len(fresh))]
        rest.remove(pick)
        chosen.append(pick)
        used.add(pick.get("outlet"))
    return chosen[:n]


def build_style(records, style_docs, methods, idx: E.Indexes, rng, depth: int, cap: int, n_random: int) -> dict:
    out = []
    for k, rec in enumerate(style_docs, start=1):
        qid = f"s{k:02d}"
        query = E.query_text(rec)
        streams = {m.name: idx.ranking(m, "whole", query, depth, exclude=rec["id"]) for m in methods}
        picked = _round_robin(streams, cap)
        items = [{"id": E.item_id(qid, d), "doc": d, "stratum": "pooled", "proposed_by": _ranks(streams, d)}
                 for d in picked]
        others = sorted([r["id"] for r in records if r["id"] != rec["id"] and r["id"] not in picked
                         and r.get("outlet") != rec.get("outlet")])
        for d in rng.sample(others, min(n_random, len(others))):
            items.append({"id": E.item_id(qid, d), "doc": d, "stratum": "random", "proposed_by": {}})
        rng.shuffle(items)
        out.append({"id": qid, "doc": rec["id"], "items": items})
    return {"chunking": "whole", "depth": depth, "cap": cap, "random_controls": n_random, "queries": out}


# ----------------------------------------------------------------- 主流程
def build_pools(records: list[dict], queries_cfg: dict, models: E.Models, *, seed: int = 20261113,
                n_dup: int = 70, n_dup_random: int = 15, topic_depth: int = 8, topic_cap: int = 10,
                style_n: int = 6, style_depth: int = 4, style_cap: int = 7, style_random: int = 1,
                synthetic: bool = False, corpus_meta: dict | None = None) -> dict:
    rng = random.Random(seed)
    methods = E.pool_methods(models)
    by_id = {r["id"]: r for r in records}
    _log(f"方法：{', '.join(m.name for m in methods)}")
    _log("建去重对……")
    dup = build_dup(records, models, methods, random.Random(rng.random()), n_dup, n_dup_random)
    idx = E.Indexes(records, models, log=_log)
    _log("建主题检索池……")
    topic = build_topic(queries_cfg["topic"], methods, idx, random.Random(rng.random()), topic_depth, topic_cap)
    _log("建写法召回池……")
    style_rng = random.Random(rng.random())
    if queries_cfg.get("style_docs"):   # 写死了范文就用写死的
        style_docs = [by_id[d] for d in queries_cfg["style_docs"] if d in by_id][:style_n]
    else:
        style_docs = pick_style_queries(records, queries_cfg.get("style_outlets", []), style_rng, style_n)
    style = build_style(records, style_docs, methods, idx, style_rng, style_depth, style_cap, style_random)

    used = set()
    for it in dup["items"]:
        used.update((it["a"], it["b"]))
    for task in (topic, style):
        for q in task["queries"]:
            used.update(it["doc"] for it in q["items"])
            if "doc" in q:
                used.add(q["doc"])
    counts = {"dup": len(dup["items"]),
              "topic": sum(len(q["items"]) for q in topic["queries"]),
              "style": sum(len(q["items"]) for q in style["queries"])}
    minutes = {t: round(counts[t] * E.SECONDS_PER_ITEM[t] / 60, 1) for t in counts}
    return {
        "version": 1,
        "synthetic": synthetic,
        "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "seed": seed,
        "corpus": corpus_meta or {},
        "methods": [m.name for m in methods],
        "models_skipped": models.skipped,
        "notes": [
            "proposed_by 记的是各方法给这一条的名次，标注页不显示，免得影响判断。",
            "主题检索池按 fixed 分块（线上同款 800/100）建；别的分块方式排进前 K 但没进池子的文章，评测时按不相关算，"
            "run_eval 会报告每个配置前 K 里标过的比例（judged@K）。",
        ],
        "estimate": {"seconds_per_item": E.SECONDS_PER_ITEM, "counts": counts, "minutes": minutes,
                     "total_minutes": round(sum(minutes.values()), 1)},
        "docs": {d: E.doc_card(by_id[d]) for d in sorted(used)},
        "tasks": {"dup": dup, "topic": topic, "style": style},
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="建待标注池子（不产生任何答案）")
    ap.add_argument("--synthetic", action="store_true", help="用合成玩具语料，输出到 evaluation/results/synthetic/")
    ap.add_argument("--corpus", type=Path)
    ap.add_argument("--queries", type=Path)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--seed", type=int, default=20261113)
    ap.add_argument("--no-dense", action="store_true", help="不加载向量模型（只用 hash / bm25）")
    ap.add_argument("--no-rerank", action="store_true", help="不加载重排模型")
    ap.add_argument("--force", action="store_true", help="已经有人标过也重建池子（标注按 id 保留，不会删）")
    args = ap.parse_args(argv)

    if args.synthetic:
        corpus = args.corpus or E.SYNTH_CORPUS
        queries = args.queries or E.SYNTH_QUERIES
        out = args.out or (E.SYNTH_OUT / "pools.json")
        E.configure_env(E.SYNTH_OUT / "embed_cache.sqlite3")
        _log(E.SYNTH_BANNER)
    else:
        corpus = args.corpus or E.CORPUS_PATH
        queries = args.queries or E.QUERIES_PATH
        out = args.out or E.POOLS_PATH
        E.configure_env()
        if not E.check_gitignored(out):
            _log(f"✗ {out} 没被 gitignore，不写（里面有第三方文章片段）。先把 evaluation/data/ 加进 .gitignore。")
            return 2
        labels = E.load_labels(E.LABELS_PATH)
        if out.exists() and any(labels["labels"].values()) and not args.force:
            _log("✗ 已经有标注了，重建池子会改变要标的内容。确定要重建就加 --force（已有标注按 id 保留）。")
            return 2

    records = E.load_corpus(corpus)
    queries_cfg = json.loads(Path(queries).read_text(encoding="utf-8"))
    t0 = time.perf_counter()
    models = E.load_models(embed=not args.no_dense, rerank=not args.no_rerank and not args.no_dense)
    pools = build_pools(records, queries_cfg, models, seed=args.seed, synthetic=args.synthetic,
                        corpus_meta={"path": str(corpus), "n_docs": len(records), "sha1": E.file_sha1(corpus)},
                        **(_synthetic_sizes() if args.synthetic else {}))
    E.write_json_atomic(out, pools)
    est = pools["estimate"]
    print(json.dumps({"out": str(out), "synthetic": args.synthetic, "methods": pools["methods"],
                      "models_skipped": pools["models_skipped"], "counts": est["counts"],
                      "minutes": est["minutes"], "total_minutes": est["total_minutes"],
                      "topic_queries": len(pools["tasks"]["topic"]["queries"]),
                      "style_queries": len(pools["tasks"]["style"]["queries"]),
                      "seconds": round(time.perf_counter() - t0, 1)}, ensure_ascii=False, indent=1))
    return 0


def _synthetic_sizes() -> dict:
    return {"n_dup": 10, "n_dup_random": 3, "topic_depth": 4, "topic_cap": 5,
            "style_n": 2, "style_depth": 3, "style_cap": 4, "style_random": 1}


if __name__ == "__main__":
    sys.exit(main())
