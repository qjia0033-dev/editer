"""评测指标（纯标准库，方便单测）。

二分类（去重）：阈值下的 precision / recall / F1、扫阈值找最佳 F1、PR-AUC（平均精度 AP）。
排序（主题检索、写法召回）：Recall@K、Precision@K、MRR、nDCG@K（二值相关）。
不确定性：bootstrap 95% 置信区间（固定种子，可复现）。
「说不准」一律不进分母，单独计数。
"""
from __future__ import annotations

import math
import random
from typing import Callable, Iterable, Sequence


def drop_unsure(items: Iterable[tuple], unsure: str = "unsure") -> tuple[list[tuple], int]:
    """[(…, label)] -> (去掉说不准后的列表, 说不准的个数)。label 是元组最后一个元素。"""
    kept, n_unsure = [], 0
    for it in items:
        if it[-1] == unsure:
            n_unsure += 1
        else:
            kept.append(it)
    return kept, n_unsure


# ----------------------------------------------------------------- 二分类
def prf_at(scores: Sequence[float], truth: Sequence[bool], threshold: float) -> dict:
    """分数 ≥ 阈值判为正。"""
    tp = fp = fn = tn = 0
    for s, t in zip(scores, truth):
        pred = s >= threshold
        if pred and t:
            tp += 1
        elif pred and not t:
            fp += 1
        elif not pred and t:
            fn += 1
        else:
            tn += 1
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"threshold": threshold, "precision": precision, "recall": recall, "f1": f1,
            "tp": tp, "fp": fp, "fn": fn, "tn": tn}


def threshold_sweep(scores: Sequence[float], truth: Sequence[bool]) -> dict:
    """把每个出现过的分数都当一次阈值，返回 F1 最高的那个（同分取阈值高的，更保守）。"""
    best = prf_at(scores, truth, math.inf)
    for th in sorted(set(scores)):
        r = prf_at(scores, truth, th)
        if r["f1"] > best["f1"] or (r["f1"] == best["f1"] and r["f1"] > 0 and th > best["threshold"]):
            best = r
    return best


def average_precision(scores: Sequence[float], truth: Sequence[bool]) -> float:
    """PR-AUC（AP 写法）：按分数降序，在每个正例处取 precision 再平均。同分一起算（不吃排序顺序的便宜）。"""
    n_pos = sum(1 for t in truth if t)
    if n_pos == 0:
        return 0.0
    pairs = sorted(zip(scores, truth), key=lambda x: -x[0])
    ap = 0.0
    tp = fp = 0
    i = 0
    while i < len(pairs):
        j = i
        group_tp = group_fp = 0
        while j < len(pairs) and pairs[j][0] == pairs[i][0]:
            if pairs[j][1]:
                group_tp += 1
            else:
                group_fp += 1
            j += 1
        tp += group_tp
        fp += group_fp
        ap += group_tp * (tp / (tp + fp))
        i = j
    return ap / n_pos


# ----------------------------------------------------------------- 排序
def recall_at_k(ranked: Sequence[str], relevant: set, k: int) -> float | None:
    if not relevant:
        return None
    return len(set(ranked[:k]) & relevant) / len(relevant)


def precision_at_k(ranked: Sequence[str], relevant: set, k: int) -> float:
    if k <= 0:
        return 0.0
    return sum(1 for d in ranked[:k] if d in relevant) / k


def mrr(ranked: Sequence[str], relevant: set) -> float | None:
    if not relevant:
        return None
    for i, d in enumerate(ranked, start=1):
        if d in relevant:
            return 1.0 / i
    return 0.0


def ndcg_at_k(ranked: Sequence[str], relevant: set, k: int) -> float | None:
    if not relevant:
        return None
    dcg = sum(1.0 / math.log2(i + 1) for i, d in enumerate(ranked[:k], start=1) if d in relevant)
    ideal = sum(1.0 / math.log2(i + 1) for i in range(1, min(k, len(relevant)) + 1))
    return dcg / ideal if ideal else 0.0


def judged_at_k(ranked: Sequence[str], judged: set, k: int) -> float:
    """前 K 里有多少比例是人标过的（低了说明池子没覆盖到这个配置，分数偏低不一定是它差）。"""
    top = list(ranked[:k])
    return sum(1 for d in top if d in judged) / len(top) if top else 0.0


def mean(values: Iterable[float | None]) -> float | None:
    vals = [v for v in values if v is not None]
    return sum(vals) / len(vals) if vals else None


# ----------------------------------------------------------------- bootstrap
def bootstrap_ci(items: Sequence, stat: Callable[[list], float | None], n: int = 1000,
                 seed: int = 7, alpha: float = 0.05) -> tuple[float | None, float | None]:
    """对 items 有放回重抽 n 次，算 stat 的 (2.5%, 97.5%) 分位。抽出来算不了（None）的那次跳过。"""
    if not items:
        return None, None
    rng = random.Random(seed)
    items = list(items)
    values = []
    for _ in range(n):
        sample = [items[rng.randrange(len(items))] for _ in items]
        v = stat(sample)
        if v is not None:
            values.append(v)
    if not values:
        return None, None
    values.sort()
    lo = values[int(math.floor(alpha / 2 * (len(values) - 1)))]
    hi = values[int(math.ceil((1 - alpha / 2) * (len(values) - 1)))]
    return lo, hi


def mean_ci(values: Sequence[float | None], n: int = 1000, seed: int = 7) -> dict:
    """一组按查询算好的分数 -> 平均值 + bootstrap 95% CI（按查询重抽）。"""
    vals = [v for v in values if v is not None]
    lo, hi = bootstrap_ci(vals, lambda s: sum(s) / len(s), n=n, seed=seed)
    return {"mean": mean(vals), "ci95": [lo, hi], "n": len(vals)}
