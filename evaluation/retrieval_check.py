"""Reproduce the public editorial regression set, without customer data or remote models."""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import chdir
import hashlib
import json
import os
from pathlib import Path
from statistics import mean
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "evaluation/tests/fixtures"
CARD = ROOT / "docs/bmi/retrieval-check.json"
sys.path.insert(0, str(ROOT))
from evaluation.metrics import mrr, prf_at, recall_at_k

MODES = ("hash", "bm25")
POSITIVE = {"转载", "同一消息改写"}
NEGATIVE = {"内容相近的新消息", "其他新闻"}
MIN_SCORE = 0.18


def load():
    data = [path.read_bytes() for path in (
        FIXTURES / "editorial_desks.json", FIXTURES / "editorial_events.json",
        FIXTURES / "editorial_key.json")]
    desks, events, key = map(json.loads, data)
    check_inputs(desks, events, key)
    return desks, events, key, hashlib.sha256(b"\x00".join(data)).hexdigest()


def check_inputs(desks, events, key):
    samples = desks["samples"]
    requests = desks["requests"]
    refs = key["references"]
    library = {aid: name for aid, name, _ in samples}
    if len(samples) != len(library) or len(set(library.values())) < 2:
        raise ValueError("范文编号重复或栏目缺失")
    if len(requests) != len(refs) or {r[0] for r in requests} != refs.keys():
        raise ValueError("来稿与答案数量或编号不符")
    if {text for _, _, text in requests} & {text for _, _, text in samples}:
        raise ValueError("来稿不能和范文相同")
    for reference in refs.values():
        if set(reference) != set(library.values()) or any(
                library.get(aid) != name for name, aid in reference.items()):
            raise ValueError("缺少参考答案或范文栏目不符")
    pairs = [a["id"] for g in events["groups"] for a in g["articles"][1:]]
    ids = [a["id"] for g in events["groups"] for a in g["articles"]]
    if not pairs or len(ids) != len(set(ids)):
        raise ValueError("新闻编号重复或测试对为空")
    if key["comparisons"].keys() != POSITIVE | NEGATIVE:
        raise ValueError("新闻组别有误")
    labels = [aid for group in key["comparisons"].values() for aid in group]
    if Counter(labels) != Counter(pairs):
        raise ValueError("每篇待检查新闻必须有且只有一个答案")


def retrieve(desks, store, resolve):
    """Pass only the body and the editor's optional library selection to the service."""
    from app.models import Article

    store.add_articles([
        Article(id=aid, title=aid, url=f"https://fixture.invalid/{aid}", source=desk,
                full_text=body, chunks=[body])
        for aid, desk, body in desks["samples"]
    ])
    libraries = sorted({desk for _, desk, _ in desks["samples"]})
    rows = []
    for mode in MODES:
        os.environ["RETRIEVAL_MODE"] = mode
        for qid, subject, text in desks["requests"]:
            for library in [None, *libraries]:
                outputs = {}
                for limit in (3, 5):
                    result = resolve(text, True, limit, library, MIN_SCORE)
                    hits = [item["article_id"] for item in result["examples"]]
                    outputs[str(limit)] = {"selected": hits, "status": result["status"]}
                rows.append({"id": qid, "subject": subject, "mode": mode,
                             "library": library, "results": outputs})
    return rows


def predict_pairs(events, flag):
    """One old story and one new story per call. No earlier test can become a candidate."""
    def article(item):
        return {"id": item["id"], "title": item["title"], "full_text": item["text"]}

    rows = []
    for group in events["groups"]:
        reference, *incoming = group["articles"]
        for item in incoming:
            new = article(item)
            flag([new], [article(reference)])
            matches = new["possible_duplicate_of"]
            rows.append({"old": reference["id"], "new": item["id"],
                         "subject": group["subject"], "flagged": bool(matches)})
    return rows


def score_style(predictions, references):
    """A shared unfiltered ranking is scored against both editorial briefs."""
    output = []
    for mode in MODES:
        for scoped in (False, True):
            rows = []
            for r in predictions:
                if r["mode"] != mode or bool(r["library"]) != scoped:
                    continue
                for desk, expected in references[r["id"]].items():
                    if scoped and desk != r["library"]:
                        continue
                    small, big = r["results"]["3"], r["results"]["5"]
                    rows.append({"id": r["id"], "subject": r["subject"], "desk": desk,
                                 "expected": expected, "selected_3": small["selected"],
                                 "selected_5": big["selected"], "status_3": small["status"]})
            stats = {"mode": mode, "scoped": scoped, "count": len(rows)}
            for k in (1, 3, 5):
                hits = sum(recall_at_k(row["selected_5" if k == 5 else "selected_3"],
                                       {row["expected"]}, k) for row in rows)
                stats[f"hits_{k}"] = int(hits)
                stats[f"recall_{k}"] = round(hits / len(rows), 5)
            stats["mrr_3"] = round(mean(
                mrr(row["selected_3"], {row["expected"]}) for row in rows), 5)
            stats["empty_3"] = sum(not r["selected_3"] for r in rows)
            output.append({**stats, "cases": rows})
    return output


def score_pairs(predictions, comparisons):
    labels = {aid: group for group, items in comparisons.items() for aid in items}
    cases = [{**row, "group": labels[row["new"]],
              "same_event": labels[row["new"]] in POSITIVE} for row in predictions]
    # The product has already made the yes/no decision, with both thresholds applied.
    measures = prf_at([int(row["flagged"]) for row in cases],
                      [row["same_event"] for row in cases], 1)
    del measures["threshold"]
    return {"count": len(cases), **{k: round(v, 5) for k, v in measures.items()}, "cases": cases}


def run():
    desks, events, key, digest = load()
    # Import app.state only inside a clean, short-lived CLI process. Its store is a singleton.
    if "app.state" in sys.modules or "app.config" in sys.modules:
        raise RuntimeError("请在独立进程运行，避免读写已有工作台")
    sys.path.insert(0, str(ROOT / "backend"))
    with TemporaryDirectory() as work, chdir(work), patch.dict(
            os.environ, {"ENV_FILE": os.devnull, "RETRIEVAL_LOG": "off"}, clear=True):
        from app.retrieval import config, dedup
        from app.services import style
        cfg = config.load()
        if cfg.dedup_method() != "hash" or cfg.rerank:
            raise RuntimeError("本次检查仅适用于本地检索")
        pairs = predict_pairs(events, dedup.flag_duplicates)
        ranked = retrieve(desks, style.state.style_store, style._resolve_style)
    return {
        "schema": 1, "dataset": "fictional-editorial-regression", "fixture_sha256": digest,
        "sample_count": len(desks["samples"]), "source_count": len(desks["requests"]),
        "style_min_score": MIN_SCORE, "style": score_style(ranked, key["references"]),
        "dedup": {"method": "hash", "content_threshold": cfg.dedup_threshold_hash,
                  "title_threshold": cfg.dedup_title_threshold,
                  **score_pairs(pairs, key["comparisons"])},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--verify", action="store_true", help="compare all cases with the saved card")
    options.add_argument("--output", type=Path, help="save JSON to a new file")
    args = parser.parse_args()
    results = run()
    if args.verify:
        if json.loads(CARD.read_text(encoding="utf-8")) != results:
            sys.exit("结果变化，请用 --output 另存并比较逐条输出")
        print("逐条复跑结果与公开记录一致")
    elif args.output:
        with args.output.open("x", encoding="utf-8") as f:
            json.dump(results, f, ensure_ascii=False, indent=2)
            f.write("\n")
    else:
        print(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
