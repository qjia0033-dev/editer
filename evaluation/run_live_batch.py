"""用真实模型跑一批编辑部流程，量结构化输出成功率、耗时、Token 和费用。

    backend/.venv/bin/python evaluation/run_live_batch.py --corpus evaluation/data/corpus.jsonl --n 30

做什么：
1. 从本机语料（英文财经新闻，马来西亚媒体为主，也有旧选文库里的美国媒体文章）里按固定随机种子挑 N 篇有全文的英文文章，另挑几篇当「风格库范文」。
   BMI 的历史文章不在手上，风格库用同一批语料里的别的文章代替。
2. 每篇走一遍真实的编辑部工作流（app/agents/），停在人工审核为止，不自动通过、不发布。
3. 从用量记录和流程事件里汇总：第一次就通过校验的比例、打回重做几次、失败几次、
   改写调用耗时 P50 / P95、开始到进审核队列的耗时、每篇 Token 和费用（单价见 app/pricing.py）。

只读 backend/.env 里的模型 key，不打印。所有数据写在临时目录，不碰 backend/data。
输出：
- evaluation/results/live_<时间>.json：每篇的明细（含文章标题和链接），只留本机。
- evaluation/results/experiments_live_<时间>.md：汇总表，只有数字和运行 id，可以提交。
"""
from __future__ import annotations

import argparse
import json
import os
import random
import statistics
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
RESULTS = ROOT / "evaluation" / "results"


def _isolate(tmp: str) -> None:
    """所有落盘路径指到临时目录；模型配置照常从 backend/.env 读。"""
    for name in ("LOCAL_STORE_PATH", "STYLE_STORE_PATH", "DRAFT_STORE_PATH", "JOB_STORE_PATH", "SOURCE_HEALTH_PATH",
                 "USAGE_STORE_PATH", "PUBLISH_ACCOUNTS_PATH", "HANDOFF_PATH"):
        os.environ[name] = os.path.join(tmp, name.lower() + ".json")
    os.environ.update({
        "EDIT_LOG_PATH": os.path.join(tmp, "edit_log.jsonl"), "PUBLISH_LOG_PATH": os.path.join(tmp, "publish_log.jsonl"),
        "RETRIEVAL_LOG_PATH": os.path.join(tmp, "retrieval_log.jsonl"), "EXPORT_DIR": os.path.join(tmp, "exports"),
        "EDITORIAL_DB_PATH": os.path.join(tmp, "editorial.sqlite3"), "WORKFLOW_SYNC": "1", "WORKFLOW_FAULTS": "off",
        "ENV_FILE": str(BACKEND / ".env"), "LOG_LEVEL": os.getenv("LOG_LEVEL", "WARNING"),
    })
    os.environ.pop("DATABASE_URL", None)


def _pick(corpus: Path, n: int, style_n: int, seed: int) -> tuple[list[dict], list[dict]]:
    rows = []
    for line in corpus.open(encoding="utf-8"):
        d = json.loads(line)
        words = len((d.get("text") or "").split())
        if d.get("language") == "en" and d.get("text_kind") == "full" and 180 <= words <= 1200:
            rows.append(d)
    rows.sort(key=lambda d: d["id"])
    rng = random.Random(seed)
    rng.shuffle(rows)
    if len(rows) < n + style_n:
        sys.exit(f"语料里合格的英文全文只有 {len(rows)} 篇，不够 {n + style_n}")
    return rows[:n], rows[n:n + style_n]


def _pct(values: list[float], q: float) -> float | None:
    if not values:
        return None
    values = sorted(values)
    k = (len(values) - 1) * q
    lo, hi = int(k), min(int(k) + 1, len(values) - 1)
    return round(values[lo] + (values[hi] - values[lo]) * (k - lo), 1)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--corpus", default=str(ROOT / "evaluation" / "data" / "corpus.jsonl"))
    ap.add_argument("--n", type=int, default=30)
    ap.add_argument("--style-n", type=int, default=6)
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--seed", type=int, default=20261113)
    ap.add_argument("--humanize", choices=("auto", "always", "never"), default="auto",
                    help="去 AI 腔：auto = AI 腔分数达到阈值才做（默认）；always = 每篇都做，用来量人话改写本身")
    args = ap.parse_args()

    tmp = tempfile.mkdtemp(prefix="editer-live-")
    _isolate(tmp)
    sys.path.insert(0, str(BACKEND))
    os.chdir(BACKEND)
    from app import state  # noqa: E402  环境变量设好以后再导入
    from app.agents import runs  # noqa: E402
    from app.config import settings  # noqa: E402
    from app.models import Article  # noqa: E402
    from app import pricing  # noqa: E402

    if not settings.rewrite_api_key:
        sys.exit("backend/.env 里没有模型 key")
    articles, style_docs = _pick(Path(args.corpus), args.n, args.style_n, args.seed)

    def to_article(d: dict, source: str) -> Article:
        text = d["text"]
        return Article(id="live-" + d["id"], title=d.get("title", ""), url=d.get("url", ""), source=source,
                       published_at=d.get("published_at"), summary=text[:300], full_text=text,
                       chunks=[text[i:i + 800] for i in range(0, min(len(text), 4000), 700)])

    state.style_store.add_articles([to_article(d, "house-style") for d in style_docs])
    batch = [to_article(d, d.get("outlet") or d.get("feed") or "news") for d in articles]
    state.store.add_candidates(batch)
    for a in batch:
        state.store.save_article(a.id)

    print(f"模型 {settings.rewrite_model}（{settings.llm_provider}），{len(batch)} 篇，{args.workers} 路并发，"
          f"风格库 {len(style_docs)} 篇", flush=True)
    started = time.time()

    def one(a: Article) -> dict:
        t0 = time.time()
        run = runs.start(a.id, user="live-batch", output_language="en", humanize=args.humanize)
        out = {"run_id": run["run_id"], "article_id": a.id, "title": a.title, "url": a.url,
               "source_words": len((a.full_text or "").split()), "status": run["status"],
               "error": run.get("error", ""), "wall_seconds": round(time.time() - t0, 1),
               "metrics": run.get("metrics") or {}, "attention_en": (run.get("state") or {}).get("attention_en") or [],
               "checks": (run.get("state") or {}).get("checks") or {},
               "style": {k: (run.get("state") or {}).get("style", {}).get(k) for k in ("status", "confidence")},
               "ai_tone": {k: ((run.get("state") or {}).get("ai_tone") or {}).get(k)
                           for k in ("score", "risk", "will_humanize", "rule_hits")},
               "humanized": {k: v for k, v in ((run.get("state") or {}).get("humanized") or {}).items() if k != "text"}}
        draft = state.draft_store.get(run.get("draft_id") or "") if run.get("draft_id") else None
        out["draft_words"] = len((draft or {}).get("content", "").split()) if draft else 0
        print(f"  {out['status']:<15} {out['wall_seconds']:>6}s  {a.title[:70]}", flush=True)
        return out

    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        results = list(pool.map(one, batch))

    calls = [r for r in state.usage_store.records if r.get("type") == "rewrite"]
    ok_calls = [c for c in calls if c.get("ok")]
    drafted = [r for r in results if r["status"] == "waiting_review"]
    first_pass = [r for r in drafted if r["metrics"].get("rewrite_calls") == 1]
    reasked = [r for r in drafted if (r["metrics"].get("rewrite_calls") or 0) >= 2]
    failed = [r for r in results if r["status"] != "waiting_review"]
    call_secs = [c["latency_ms"] / 1000 for c in ok_calls]
    to_review = [r["metrics"]["seconds_to_review"] for r in drafted if r["metrics"].get("seconds_to_review") is not None]
    costs = [r["metrics"].get("cost_usd") or 0 for r in results]
    tin = [r["metrics"].get("tokens_in") or 0 for r in results]
    tout = [r["metrics"].get("tokens_out") or 0 for r in results]
    hit = sum(int((c.get("usage") or {}).get("prompt_cache_hit_tokens") or 0) for c in calls)
    prompt = sum(int((c.get("usage") or {}).get("prompt_tokens") or 0) for c in calls)
    attention = {}
    for r in drafted:
        for a in r["attention_en"]:
            key = a.split("(")[0].strip()
            attention[key] = attention.get(key, 0) + 1
    tone_scores = [r["ai_tone"]["score"] for r in drafted if r["ai_tone"].get("score") is not None]
    hz_runs = [r for r in drafted if r["humanized"]]
    hz_ok = [r for r in hz_runs if r["humanized"].get("ok")]
    hz_calls = [c for c in state.usage_store.records if c.get("type") in ("translate", "polish", "humanize")]
    summary = {
        "model": settings.rewrite_model, "provider": settings.llm_provider, "articles": len(results),
        "workers": args.workers, "seed": args.seed, "seconds_total": round(time.time() - started, 1),
        "reached_review": len(drafted), "failed": len(failed),
        "first_pass": len(first_pass), "reasked_once": len(reasked),
        "first_pass_rate": round(len(first_pass) / len(results), 3) if results else None,
        "valid_after_reask_rate": round(len(drafted) / len(results), 3) if results else None,
        "rewrite_calls": len(calls), "rewrite_calls_failed": len(calls) - len(ok_calls),
        "call_seconds_p50": _pct(call_secs, .5), "call_seconds_p95": _pct(call_secs, .95),
        "to_review_seconds_p50": _pct(to_review, .5), "to_review_seconds_p95": _pct(to_review, .95),
        "tokens_in_mean": round(statistics.mean(tin)) if tin else None,
        "tokens_out_mean": round(statistics.mean(tout)) if tout else None,
        "cache_hit_share": round(hit / prompt, 3) if prompt else None,
        "cost_usd_total": round(sum(costs), 4), "cost_usd_per_article": round(statistics.mean(costs), 5) if costs else None,
        "price": pricing.prices(),
        "drafts_with_dropped_figures": sum(1 for r in drafted if r["checks"].get("dropped_numbers")),
        "reask_reasons": [r["checks"].get("reasked_reason", "")[:160] for r in drafted if r["checks"].get("reasked_reason")],
        "style_status": {s: sum(1 for r in results if r["style"].get("status") == s)
                         for s in sorted({r["style"].get("status") for r in results if r["style"].get("status")})},
        "attention": attention,
        "humanize_mode": args.humanize,
        "ai_tone_mean": round(statistics.mean(tone_scores), 1) if tone_scores else None,
        "ai_tone_max": max(tone_scores) if tone_scores else None,
        "ai_tone_at_or_above_32": sum(1 for x in tone_scores if x >= 32),
        "humanize_ran": len(hz_runs), "humanize_ok": len(hz_ok),
        "humanize_failed_reasons": [r["humanized"].get("reason", "")[:160] for r in hz_runs if not r["humanized"].get("ok")],
        "humanize_score_before_mean": round(statistics.mean(r["humanized"]["score_before"] for r in hz_ok), 1) if hz_ok else None,
        "humanize_score_after_mean": round(statistics.mean(r["humanized"]["score_after"] for r in hz_ok), 1) if hz_ok else None,
        "humanize_model_calls": len(hz_calls),
        "humanize_cost_usd": round(sum(pricing.estimate(c.get("usage")) for c in hz_calls), 4),
        "humanize_seconds_p50": _pct([c["latency_ms"] / 1000 for c in hz_calls if c.get("ok")], .5),
        "failure_reasons": [r["error"][:200] for r in failed],
    }

    stamp = time.strftime("%Y%m%d-%H%M%S")
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / f"live_{stamp}.json").write_text(json.dumps({"summary": summary, "runs": results}, ensure_ascii=False,
                                                           indent=2), encoding="utf-8")
    lines = [f"# 真实模型批量运行 {stamp}", "",
             f"模型 `{summary['model']}`（{summary['provider']}），{summary['articles']} 篇英文财经新闻（本机语料，马来西亚媒体为主）→ 英文稿，"
             f"{summary['workers']} 路并发，随机种子 {summary['seed']}。每篇停在人工审核，没有自动通过。", "",
             "| 指标 | 数值 |", "|---|---|"]
    for k in ("reached_review", "failed", "first_pass", "reasked_once", "first_pass_rate", "valid_after_reask_rate",
              "rewrite_calls", "rewrite_calls_failed", "call_seconds_p50", "call_seconds_p95", "to_review_seconds_p50",
              "to_review_seconds_p95", "tokens_in_mean", "tokens_out_mean", "cache_hit_share", "cost_usd_per_article",
              "cost_usd_total", "drafts_with_dropped_figures", "seconds_total", "humanize_mode", "ai_tone_mean",
              "ai_tone_max", "ai_tone_at_or_above_32", "humanize_ran", "humanize_ok", "humanize_score_before_mean",
              "humanize_score_after_mean", "humanize_model_calls", "humanize_cost_usd"):
        lines.append(f"| {k} | {summary[k]} |")
    lines += ["", f"风格检索状态：{summary['style_status']}", "", f"审核提示：{summary['attention']}", "",
              f"单价（美元 / 百万 Token）：{summary['price']}", "", "运行 id：" + "、".join(r["run_id"] for r in results)]
    if summary["reask_reasons"]:
        lines += ["", "第一次输出被打回的原因："] + [f"- {x}" for x in summary["reask_reasons"]]
    if summary["humanize_failed_reasons"]:
        lines += ["", "去 AI 腔没成功的原因："] + [f"- {x}" for x in summary["humanize_failed_reasons"]]
    if summary["failure_reasons"]:
        lines += ["", "失败原因："] + [f"- {x}" for x in summary["failure_reasons"]]
    md = RESULTS / f"experiments_live_{stamp}.md"
    md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    print(f"\n汇总：{md}\n明细：{RESULTS / f'live_{stamp}.json'}（只留本机）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
