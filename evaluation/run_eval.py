"""跑全部检索配置，对照人工标注出实验表。标注不够数就拒绝运行。

配置网格：
- 主题检索 / 写法召回：检索方式（hash / bm25 / 每个向量模型的 dense / hybrid RRF / hybrid 加权）
  × 分块（whole / fixed 800-100 / sentence_window 3-2）× 聚合（max / mean_top2）× 重排（关 / 每个本机重排模型）
  × K（3 / 5 / 10，同一次排名算多个 K）。每个查询都量延迟。
- 去重：每种相似度（hash / bm25 / 标题 / 每个向量模型 / hybrid / 交叉编码器）扫阈值找最佳 F1、算 PR-AUC，
  再加线上规则（内容 ≥ 阈值 或 标题 ≥ 0.9）在几个候选阈值下的表现。

输出：evaluation/results/<时间>.json（全部数字和排名，只留本机）和 experiments_<时间>.md（实验表，只有 id 和标题）。

用法：
    backend/.venv/bin/python evaluation/run_eval.py              # 真实标注（不够数会拒绝）
    backend/.venv/bin/python evaluation/run_eval.py --synthetic  # 合成玩具数据，只验证流程能跑通
"""
from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import evallib as E  # noqa: E402
import metrics as M  # noqa: E402

KS = (3, 5, 10)
DEDUP_THRESHOLDS = (0.75, 0.8, 0.85, 0.9)
TITLE_THRESHOLD = 0.9
RANK_DEPTH = 20


def _log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def _r(x, nd=4):
    return None if x is None else round(float(x), nd)


# ----------------------------------------------------------------- 配置
def retrieval_methods(models: E.Models) -> list[E.Method]:
    out = [E.Method("hash"), E.Method("bm25")]
    out += [E.Method("dense", m) for m in models.embedders]
    out += [E.Method("hybrid", m) for m in models.embedders]
    default = models.first_multilingual()
    if default:
        out.append(E.Method("hybrid-w", default))
    return out


def query_configs(models: E.Models, chunkings: list[str], rerank: bool = True) -> list[dict]:
    configs = []
    for m in retrieval_methods(models):
        for ch in chunkings:
            for agg in (["max"] if ch == "whole" else ["max", "mean_top2"]):
                for rr in [None] + (list(models.rerankers) if rerank else []):
                    method = E.Method(m.kind, m.model, rr)
                    name = f"{method.name} · {ch} · {agg}"
                    configs.append({"name": name, "method": method.name, "chunking": ch,
                                    "aggregation": agg, "rerank": rr})
    return configs


def _nearest_rank(sorted_vals: list[float], p: float) -> float:
    return sorted_vals[max(0, math.ceil(p * len(sorted_vals)) - 1)]


# ----------------------------------------------------------------- 排序类任务
def _judgements(labels: dict, task: str, qid: str) -> tuple[set, set, int]:
    rel, judged, unsure = set(), set(), 0
    for iid, v in E.task_labels(labels, task).items():
        q, d = E.split_item_id(iid)
        if q != qid:
            continue
        if v == E.UNSURE:
            unsure += 1
            continue
        judged.add(d)
        if v == E.POSITIVE[task]:
            rel.add(d)
    return rel, judged, unsure


def eval_ranking_task(task: str, queries: list[dict], labels: dict, idx: E.Indexes, configs: list[dict],
                      bootstrap_n: int) -> dict:
    """queries: [{id, query, exclude}]。返回每个配置的指标、延迟和每个查询的前 20 名。"""
    truth = {q["id"]: _judgements(labels, task, q["id"]) for q in queries}
    rows = []
    for cfg in configs:
        method = E.Method.parse(cfg["method"])
        index = idx.get(method, cfg["chunking"])
        per_query, latencies = {}, []
        with E.no_query_cache(idx.models):
            for q in queries:
                t0 = time.perf_counter()
                hits = index.search(q["query"], n=RANK_DEPTH, exclude=q.get("exclude"),
                                    aggregation=cfg["aggregation"], rerank_cache=E.RerankCache())
                latencies.append((time.perf_counter() - t0) * 1000)
                ranking = [d for d, _ in hits]
                rel, judged, _ = truth[q["id"]]
                m = {"mrr": M.mrr(ranking, rel), "judged@10": M.judged_at_k(ranking, judged, 10)}
                for k in KS:
                    m[f"recall@{k}"] = M.recall_at_k(ranking, rel, k)
                    m[f"precision@{k}"] = M.precision_at_k(ranking, rel, k)
                    m[f"ndcg@{k}"] = M.ndcg_at_k(ranking, rel, k)
                per_query[q["id"]] = {"ranking": ranking, "scores": [_r(s, 6) for _, s in hits],
                                      "metrics": {k: _r(v) for k, v in m.items()}}
        keys = list(next(iter(per_query.values()))["metrics"]) if per_query else []
        summary = {}
        for key in keys:
            vals = [pq["metrics"][key] for pq in per_query.values()]
            if key in ("ndcg@10", "recall@10", "recall@5", "mrr"):
                ci = M.mean_ci(vals, n=bootstrap_n)
                summary[key] = {"mean": _r(ci["mean"]), "ci95": [_r(v) for v in ci["ci95"]], "n": ci["n"]}
            else:
                summary[key] = {"mean": _r(M.mean(vals))}
        lat = sorted(latencies)
        rows.append({**cfg, "metrics": summary,
                     "latency_ms": {"p50": _r(statistics.median(lat), 1) if lat else None,
                                    "p95": _r(_nearest_rank(lat, 0.95), 1) if lat else None,
                                    "mean": _r(statistics.fmean(lat), 1) if lat else None},
                     "index_seconds": _r(index.index_seconds, 2),
                     "per_query": per_query})
        _log(f"  {task} {cfg['name']}: nDCG@10={summary.get('ndcg@10', {}).get('mean')}")
    rows.sort(key=lambda r: (r["metrics"].get("ndcg@10", {}).get("mean") or 0), reverse=True)
    return {"queries": [{"id": q["id"], "query": q.get("display", q["query"])} for q in queries],
            "judgements": {qid: {"relevant": len(t[0]), "judged": len(t[1]), "unsure": t[2]}
                           for qid, t in truth.items()},
            "configs": rows}


# ----------------------------------------------------------------- 去重
def dup_methods(models: E.Models) -> list[E.Method]:
    out = [E.Method("hash"), E.Method("bm25"), E.Method("title")]
    out += [E.Method("dense", m) for m in models.embedders]
    out += [E.Method("hybrid", m) for m in models.embedders]
    default = models.first_multilingual()
    if default:
        out.append(E.Method("hybrid-w", default))
    out += [E.Method("rerank", None, r) for r in models.rerankers]
    return out


def _dup_row(name: str, scores: list[float], truth: list[bool], bootstrap_n: int, extra: dict | None = None) -> dict:
    best = M.threshold_sweep(scores, truth)
    th = best["threshold"]
    items = list(zip(scores, truth))
    lo, hi = M.bootstrap_ci(items, lambda s: M.prf_at([x for x, _ in s], [t for _, t in s], th)["f1"],
                            n=bootstrap_n)
    row = {"method": name, "pr_auc": _r(M.average_precision(scores, truth)),
           "best": {k: (_r(v) if isinstance(v, float) else v) for k, v in best.items()},
           "best_f1_ci95": [_r(lo), _r(hi)]}
    row["at_thresholds"] = {str(t): {k: (_r(v) if isinstance(v, float) else v)
                                     for k, v in M.prf_at(scores, truth, t).items()} for t in DEDUP_THRESHOLDS}
    if extra:
        row.update(extra)
    return row


def eval_dup(records: list[dict], labels: dict, models: E.Models, bootstrap_n: int) -> dict:
    pos = {r["id"]: i for i, r in enumerate(records)}
    pairs, truth, unsure, missing = [], [], 0, 0
    for pid, v in sorted(E.task_labels(labels, "dup").items()):
        if v == E.UNSURE:
            unsure += 1
            continue
        a, b = E.split_pair_id(pid)
        if a not in pos or b not in pos:
            missing += 1
            continue
        pairs.append((pos[a], pos[b]))
        truth.append(v == E.POSITIVE["dup"])
    cache: dict = {}
    per_method: dict[str, list[float]] = {}
    rows = []
    for m in dup_methods(models):
        t0 = time.perf_counter()
        if m.kind == "rerank":
            scores = E.rerank_pairs(m.rerank, pairs, records, models)
            name = f"rerank:{m.rerank}"
        else:
            s = E.pair_matrix(m, records, models, cache)
            scores = [float(s[i, j]) for i, j in pairs]
            name = m.name
        per_method[name] = scores
        rows.append(_dup_row(name, scores, truth, bootstrap_n,
                             {"seconds": _r(time.perf_counter() - t0, 2)}))
        _log(f"  去重 {name}: PR-AUC={rows[-1]['pr_auc']}")
    rows.sort(key=lambda r: r["pr_auc"] or 0, reverse=True)

    # 线上规则：内容相似度 ≥ 阈值 或 标题 Jaccard ≥ 0.9（app.retrieval.dedup.flag_duplicates）
    rules = []
    title = per_method.get("title", [0.0] * len(pairs))
    content_methods = [n for n in (f"dense:{models.first_multilingual()}", "hash") if n in per_method]
    for cm in content_methods:
        for t in DEDUP_THRESHOLDS:
            pred = [1.0 if (c >= t or ti >= TITLE_THRESHOLD) else 0.0 for c, ti in zip(per_method[cm], title)]
            r = M.prf_at(pred, truth, 0.5)
            items = list(zip(pred, truth))
            lo, hi = M.bootstrap_ci(items, lambda s: M.prf_at([x for x, _ in s], [y for _, y in s], 0.5)["f1"],
                                    n=bootstrap_n)
            rules.append({"rule": f"{cm} ≥ {t} 或 标题 ≥ {TITLE_THRESHOLD}", "content": cm, "threshold": t,
                          **{k: (_r(v) if isinstance(v, float) else v) for k, v in r.items() if k != "threshold"},
                          "f1_ci95": [_r(lo), _r(hi)]})
    return {"n_pairs": len(pairs), "n_same": sum(truth), "n_different": len(truth) - sum(truth),
            "n_unsure": unsure, "n_missing_docs": missing,
            "pairs": [[records[i]["id"], records[j]["id"]] for i, j in pairs], "truth": truth,
            "scores": {k: [_r(v, 6) for v in vals] for k, vals in per_method.items()},
            "methods": rows, "production_rule": rules}


# ----------------------------------------------------------------- 实验表
def _fmt(x, nd=3):
    return "–" if x is None else f"{x:.{nd}f}"


def _ci(entry):
    lo, hi = (entry or {}).get("ci95", [None, None])
    return f"{_fmt((entry or {}).get('mean'))} [{_fmt(lo)}, {_fmt(hi)}]"


def to_markdown(res: dict) -> str:
    L = []
    if res["synthetic"]:
        L += [f"> **{E.SYNTH_BANNER}**", ""]
    L += [f"# 检索评测实验表（{res['created_at']}）", ""]
    lc = res["label_counts"]
    L += [f"- 语料：{res['corpus'].get('n_docs')} 篇（sha1 {str(res['corpus'].get('sha1'))[:10]}）",
          f"- 去重标注：{lc['dup_judged']} 对（是同一件事 {lc['dup_same']} / 不是 {lc['dup_judged'] - lc['dup_same']}），"
          f"「说不准」{lc['dup_unsure']} 对不计入",
          f"- 主题检索：{len(lc['topic_queries'])} 个查询标完；写法召回：{len(lc['style_queries'])} 篇范文标完",
          f"- 用到的模型：{', '.join(res['models']['embed']) or '无'}；重排：{', '.join(res['models']['rerank']) or '无'}；"
          f"本机没有、跳过：{', '.join(res['models']['skipped']) or '无'}",
          "- 95% CI 是按查询（或按文章对）bootstrap 1000 次；查询只有十来个，区间会很宽，排名靠前的几个往往分不出高下。",
          "- 没标过的文章按“不相关”算；judged@10 是前 10 名里人标过的比例，低的配置分数可能被低估。", ""]

    topic = res.get("topic")
    if topic:
        L += ["## 主题检索", "", "按 nDCG@10 从高到低。延迟是单个查询（含重排），不含建索引。", "",
              "| # | 配置 | nDCG@10 [95% CI] | Recall@5 | Recall@10 | MRR | P@5 | judged@10 | 延迟 p50 / p95 ms |",
              "|---|---|---|---|---|---|---|---|---|"]
        for i, r in enumerate(topic["configs"], 1):
            m = r["metrics"]
            L.append(f"| {i} | `{r['name']}` | {_ci(m.get('ndcg@10'))} | {_fmt(m['recall@5']['mean'])} | "
                     f"{_fmt(m['recall@10']['mean'])} | {_fmt(m['mrr']['mean'])} | {_fmt(m['precision@5']['mean'])} | "
                     f"{_fmt(m['judged@10']['mean'], 2)} | {_fmt(r['latency_ms']['p50'], 1)} / {_fmt(r['latency_ms']['p95'], 1)} |")
        L += ["", "查询：" + "；".join(f"{q['id']} `{q['query']}`" for q in topic["queries"]), ""]

    dup = res.get("dup")
    if dup:
        L += ["## 去重", "",
              "按 PR-AUC 从高到低。最佳阈值是在同一批标注上挑的，F1 偏乐观；定线上阈值前最好留一部分标注做验证。", "",
              "| # | 相似度 | PR-AUC | 最佳阈值 | Precision | Recall | F1 [95% CI] |", "|---|---|---|---|---|---|---|"]
        for i, r in enumerate(dup["methods"], 1):
            b = r["best"]
            lo, hi = r["best_f1_ci95"]
            L.append(f"| {i} | `{r['method']}` | {_fmt(r['pr_auc'])} | {_fmt(b['threshold'])} | {_fmt(b['precision'])} | "
                     f"{_fmt(b['recall'])} | {_fmt(b['f1'])} [{_fmt(lo)}, {_fmt(hi)}] |")
        if dup["production_rule"]:
            L += ["", "线上规则（`app/retrieval/dedup.py`：内容 ≥ 阈值 或 标题 Jaccard ≥ 0.9）：", "",
                  "| 规则 | Precision | Recall | F1 [95% CI] |", "|---|---|---|---|"]
            for r in dup["production_rule"]:
                lo, hi = r["f1_ci95"]
                L.append(f"| {r['rule']} | {_fmt(r['precision'])} | {_fmt(r['recall'])} | {_fmt(r['f1'])} [{_fmt(lo)}, {_fmt(hi)}] |")
        L.append("")

    style = res.get("style")
    if style:
        L += ["## 写法召回", "", "拿范文当查询找写法相近的文章（排除范文自己），按 nDCG@10 从高到低。", "",
              "| # | 配置 | nDCG@10 [95% CI] | P@5 | Recall@5 | Recall@10 | MRR | judged@10 |",
              "|---|---|---|---|---|---|---|---|"]
        for i, r in enumerate(style["configs"], 1):
            m = r["metrics"]
            L.append(f"| {i} | `{r['name']}` | {_ci(m.get('ndcg@10'))} | {_fmt(m['precision@5']['mean'])} | "
                     f"{_fmt(m['recall@5']['mean'])} | {_fmt(m['recall@10']['mean'])} | {_fmt(m['mrr']['mean'])} | "
                     f"{_fmt(m['judged@10']['mean'], 2)} |")
        L += ["", "范文：" + "；".join(f"{q['id']} {q['query']}" for q in style["queries"]), ""]
    elif res.get("style_skipped"):
        L += ["## 写法召回", "", res["style_skipped"], ""]

    L += ["## 选型说明（人来写）", "", "（看完上面几张表后在这里写：选了哪个配置、为什么、代价是什么。）", ""]
    return "\n".join(L)


# ----------------------------------------------------------------- 主流程
def evaluate(records, pools, labels, models, *, synthetic: bool, chunkings: list[str], rerank: bool = True,
             bootstrap_n: int = 1000, ready: E.Readiness, min_style: int = E.MIN_STYLE_QUERIES) -> dict:
    by_id = {r["id"]: r for r in records}
    idx = E.Indexes(records, models, log=_log)
    configs = query_configs(models, chunkings, rerank)
    res = {"synthetic": synthetic, "banner": E.SYNTH_BANNER if synthetic else None, "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "corpus": pools.get("corpus", {}),
           "models": {"embed": list(models.embedders), "rerank": list(models.rerankers), "skipped": models.skipped},
           "label_counts": {"dup_judged": ready.dup_judged, "dup_same": ready.dup_pos, "dup_unsure": ready.dup_unsure,
                            "topic_queries": ready.topic_ready, "style_queries": ready.style_ready},
           "grid": {"chunkings": chunkings, "ks": list(KS), "dedup_thresholds": list(DEDUP_THRESHOLDS),
                    "title_threshold": TITLE_THRESHOLD, "rerank_top_n": E.RERANK_TOP_N}}

    _log("去重……")
    res["dup"] = eval_dup(records, labels, models, bootstrap_n)

    _log("主题检索……")
    topic_q = [{"id": q["id"], "query": q["text"]} for q in pools["tasks"]["topic"]["queries"]
               if q["id"] in ready.topic_ready]
    res["topic"] = eval_ranking_task("topic", topic_q, labels, idx, configs, bootstrap_n)

    style_q = [{"id": q["id"], "query": E.query_text(by_id[q["doc"]]), "exclude": q["doc"],
                "display": f"{q['doc']}「{by_id[q['doc']].get('title', '')}」"}
               for q in pools["tasks"]["style"]["queries"] if q["id"] in ready.style_ready and q["doc"] in by_id]
    if len(style_q) >= min_style:
        _log("写法召回……")
        style_cfgs = [c for c in configs if c["aggregation"] == "max"]
        res["style"] = eval_ranking_task("style", style_q, labels, idx, style_cfgs, bootstrap_n)
    else:
        res["style_skipped"] = f"写法召回标完的范文只有 {len(style_q)} 篇（至少要 {min_style} 篇），这次先不算。"
    return res


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="跑检索评测（标注不够数会拒绝）")
    ap.add_argument("--synthetic", action="store_true", help="合成玩具数据演练，输出标 SYNTHETIC")
    ap.add_argument("--pools", type=Path)
    ap.add_argument("--labels", type=Path)
    ap.add_argument("--corpus", type=Path)
    ap.add_argument("--out-dir", type=Path)
    ap.add_argument("--no-dense", action="store_true", help="不加载向量模型")
    ap.add_argument("--no-rerank", action="store_true", help="不跑重排配置")
    ap.add_argument("--quick", action="store_true", help="只跑 fixed 分块（省时间）")
    ap.add_argument("--bootstrap", type=int, default=1000)
    args = ap.parse_args(argv)

    if args.synthetic:
        out_dir = args.out_dir or E.SYNTH_OUT
        # 合成演练的数字没有意义：只许写进 results/synthetic/（整个目录不进 git）
        if not _inside(out_dir, E.SYNTH_OUT):
            _log(f"✗ 合成演练的结果只能写进 {E.SYNTH_OUT}，不能写到 {out_dir}。")
            return 2
        E.configure_env(E.SYNTH_OUT / "embed_cache.sqlite3")
        corpus_path = args.corpus or E.SYNTH_CORPUS
        labels_path = args.labels or E.SYNTH_LABELS
        pools_path = args.pools or (E.SYNTH_OUT / "pools.json")
        gate = {"min_dup": 6, "min_topic": 2, "min_style": 1, "done_share": 0.0}
        _log(E.SYNTH_BANNER)
    else:
        out_dir = args.out_dir or E.RESULTS_DIR
        E.configure_env()
        corpus_path = args.corpus or E.CORPUS_PATH
        labels_path = args.labels or E.LABELS_PATH
        pools_path = args.pools or E.POOLS_PATH
        gate = {}

    if not pools_path.exists():
        if not args.synthetic:
            _log("✗ 还没有待标注池子。先运行 backend/.venv/bin/python evaluation/make_pools.py")
            return 2
        import make_pools
        make_pools.main(["--synthetic", "--out", str(pools_path)] + (["--no-dense"] if args.no_dense else []))
    pools = json.loads(pools_path.read_text(encoding="utf-8"))
    if pools.get("synthetic") != args.synthetic:
        _log("✗ 池子和模式对不上（合成池子不能配真实标注，反过来也不行）。")
        return 2
    labels = E.load_labels(labels_path)
    ready = E.readiness(pools, labels, **gate)
    if not ready.ok:
        _log("✗ " + ready.message)
        return 2

    records = E.load_corpus(corpus_path)
    t0 = time.perf_counter()
    models = E.load_models(embed=not args.no_dense, rerank=not args.no_rerank and not args.no_dense)
    chunkings = ["fixed"] if args.quick else list(E.CHUNKINGS)
    res = evaluate(records, pools, labels, models, synthetic=args.synthetic, chunkings=chunkings,
                   rerank=not args.no_rerank, bootstrap_n=args.bootstrap, ready=ready,
                   min_style=gate.get("min_style", E.MIN_STYLE_QUERIES))
    res["seconds"] = round(time.perf_counter() - t0, 1)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / f"{stamp}.json"
    md_path = out_dir / f"experiments_{stamp}.md"
    # 完整结果（每个查询的排名和标题）只留本机：写到会被提交的地方就拒绝
    if not E.check_gitignored(json_path):
        _log(f"✗ {json_path} 没被 .gitignore 忽略，不写（完整结果只留本机）。换个 --out-dir，或用默认的 evaluation/results/。")
        return 2
    E.write_json_atomic(json_path, res)
    md_path.write_text(to_markdown(res), encoding="utf-8")
    top = res["topic"]["configs"][0] if res["topic"]["configs"] else None
    print(json.dumps({"synthetic": args.synthetic, "banner": E.SYNTH_BANNER if args.synthetic else None,
                      "results": str(json_path), "table": str(md_path),
                      "topic_configs": len(res["topic"]["configs"]),
                      "style_configs": len(res.get("style", {}).get("configs", [])),
                      "dup_methods": len(res["dup"]["methods"]),
                      "top_topic_config": top["name"] if top else None,
                      "seconds": res["seconds"]}, ensure_ascii=False, indent=1))
    return 0


def _inside(path: Path, root: Path) -> bool:
    try:
        Path(path).resolve().relative_to(Path(root).resolve())
        return True
    except ValueError:
        return False


if __name__ == "__main__":
    sys.exit(main())
