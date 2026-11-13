"""列出失败案例，按粗分类归堆，给人写“失败类型 + 改进”用。标注不够数就拒绝运行。

读 run_eval 的结果 json（默认最新一份），选一个配置：
- 去重：默认 PR-AUC 最高的相似度，用它的最佳阈值；列漏判（标“是同一件事”但分数低于阈值）和误判（标“不是”但分数过线）。
- 主题检索 / 写法召回：默认 nDCG@10 最高的配置；列漏召（相关但不在前 K）和误召（前 K 里标了不相关）。

分类是启发式的（一条可以落进好几类），只是帮人先归堆，最后由人判断：
- 跨语种：两边语言不同
- 同公司不同事：标了“不是”，但标题里有同一个专有名词
- 标题改写：标了“是同一件事”、同一种语言，但标题几乎没有共同的词
- 短文本：正文很短或只有 RSS 摘要
- 模板噪音多：正文里短行、重复行、“阅读更多 / 订阅”之类的行占比高
输出 evaluation/results/failure_cases_<时间>.md（只有 id、标题、媒体、分数，没有正文；只留本机）。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import evallib as E  # noqa: E402

CATEGORIES = {
    "cross_language": "跨语种",
    "same_company_different_event": "同公司不同事",
    "headline_rewrite": "标题改写",
    "short_text": "短文本",
    "boilerplate_heavy": "模板噪音多",
    "other": "其他",
}
# 每类的改进方向（通用思路，不含任何评测数字）
IDEAS = {
    "cross_language": "换多语向量模型或给跨语种对单独定阈值；也可以先把标题翻成同一种语言再比。",
    "same_company_different_event": "相似度之外再看发布日期差、金额 / 百分比等关键数字是否一致；同一实体不等于同一事件。",
    "headline_rewrite": "别依赖标题相似度，用正文开头几句的向量；标题 Jaccard 只当加分项。",
    "short_text": "只有摘要的先补抓全文；抓不到的用更严的阈值，或在界面上标“信息不足”。",
    "boilerplate_heavy": "入库前清掉页眉页脚、“阅读更多 / 订阅 / 分享”等模板行，再算向量。",
    "other": "逐条人工看，归纳出新的类别。",
}
SHORT_CHARS = 600
_MARKERS = re.compile(r"read more|subscribe|advertisement|share this|baca juga|langgan|相关新闻|延伸阅读|订阅|版权所有|©",
                      re.I)
_PROPER = re.compile(r"\b[A-Z][A-Za-z0-9&.\-]{2,}\b")
_STOP_PROPER = {"The", "This", "That", "With", "From", "After", "Before", "Why", "How", "What", "Who", "When",
                "Here", "Its", "Not", "New", "Says", "Said", "And", "For", "Synthetic", "Sintetik"}
_CJK_RUN = re.compile("[㐀-鿿]{2,}")


def boilerplate_ratio(text: str) -> float:
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    if not lines:
        return 0.0
    counts = Counter(lines)
    noisy = sum(1 for ln in lines if len(ln) < 25 or _MARKERS.search(ln) or counts[ln] > 1)
    return noisy / len(lines)


def proper_nouns(title: str) -> set[str]:
    out = {w for w in _PROPER.findall(title or "") if w not in _STOP_PROPER}
    for run in _CJK_RUN.findall(title or ""):
        out.update(run[i:i + 2] for i in range(len(run) - 1))
    return out


def title_overlap(a: str, b: str) -> float:
    from app.retrieval.dedup import _title_tokens
    ta, tb = _title_tokens(a), _title_tokens(b)
    return len(ta & tb) / len(ta | tb) if ta and tb else 0.0


def doc_traits(rec: dict) -> set[str]:
    out = set()
    if (rec.get("chars") or len(rec.get("text") or "")) < SHORT_CHARS or rec.get("text_kind") == "summary":
        out.add("short_text")
    if boilerplate_ratio(rec.get("text") or "") >= 0.4:
        out.add("boilerplate_heavy")
    return out


def categorize_pair(a: dict, b: dict, same: bool) -> list[str]:
    cats = set(doc_traits(a) | doc_traits(b))
    if (a.get("language") or "") != (b.get("language") or ""):
        cats.add("cross_language")
    elif same and title_overlap(a.get("title"), b.get("title")) < 0.25:
        cats.add("headline_rewrite")
    if not same and proper_nouns(a.get("title")) & proper_nouns(b.get("title")):
        cats.add("same_company_different_event")
    return sorted(cats) or ["other"]


def categorize_query(query_lang: str | None, doc: dict) -> list[str]:
    cats = set(doc_traits(doc))
    if query_lang and doc.get("language") and query_lang != doc.get("language"):
        cats.add("cross_language")
    return sorted(cats) or ["other"]


# ----------------------------------------------------------------- 收集
def dup_cases(res: dict, by_id: dict, method: str | None) -> tuple[str, float, list[dict]]:
    dup = res["dup"]
    row = next((r for r in dup["methods"] if r["method"] == method), None) if method else dup["methods"][0]
    if row is None:
        raise SystemExit(f"结果里没有去重方法 {method}；可选：{', '.join(r['method'] for r in dup['methods'])}")
    th = row["best"]["threshold"]
    scores = dup["scores"][row["method"]]
    cases = []
    for (a, b), same, s in zip(dup["pairs"], dup["truth"], scores):
        pred = s is not None and s >= th
        if pred == same:
            continue
        ra, rb = by_id.get(a, {"id": a}), by_id.get(b, {"id": b})
        cases.append({"kind": "漏判（其实是同一件事）" if same else "误判（其实不是）", "score": s,
                      "a": ra, "b": rb, "cats": categorize_pair(ra, rb, same)})
    return row["method"], th, cases


def ranking_cases(task: str, res: dict, labels: dict, by_id: dict, query_meta: dict, config: str | None,
                  k: int) -> tuple[str, list[dict]]:
    section = res[task]
    row = next((r for r in section["configs"] if r["name"] == config), None) if config else section["configs"][0]
    if row is None:
        raise SystemExit(f"结果里没有配置 {config}")
    judged = E.task_labels(labels, task)
    cases = []
    for qid, pq in row["per_query"].items():
        rel = {E.split_item_id(i)[1] for i, v in judged.items() if E.split_item_id(i)[0] == qid and v == E.POSITIVE[task]}
        neg = {E.split_item_id(i)[1] for i, v in judged.items()
               if E.split_item_id(i)[0] == qid and v not in (E.POSITIVE[task], E.UNSURE)}
        top = pq["ranking"][:k]
        qlang = query_meta.get(qid, {}).get("lang")
        for d in sorted(rel - set(top)):
            rank = pq["ranking"].index(d) + 1 if d in pq["ranking"] else None
            doc = by_id.get(d, {"id": d})
            cases.append({"kind": f"漏召（相关但不在前 {k}）", "query": qid, "rank": rank, "doc": doc,
                          "cats": categorize_query(qlang, doc)})
        for d in top:
            if d in neg:
                doc = by_id.get(d, {"id": d})
                cases.append({"kind": f"误召（前 {k} 里不相关）", "query": qid, "rank": top.index(d) + 1, "doc": doc,
                              "cats": categorize_query(qlang, doc)})
    return row["name"], cases


# ----------------------------------------------------------------- 输出
def _t(rec: dict) -> str:
    return f"`{rec.get('id')}` {rec.get('title', '')}（{rec.get('outlet', '')}，{rec.get('language', '')}）"


def to_markdown(res, dup_part, topic_part, style_part, k: int) -> tuple[str, dict]:
    L, summary = [], {}
    if res.get("synthetic"):
        L += [f"> **{E.SYNTH_BANNER}**", ""]
    L += [f"# 失败案例（基于 {res['created_at']} 的评测结果）", "",
          "分类是启发式的，一条可以在好几类里；最后归类、写改进由人来。没有正文，只有 id 和标题。", ""]

    def section(title, cases, fmt):
        counts = Counter(c for case in cases for c in case["cats"])
        summary[title] = {CATEGORIES[c]: n for c, n in counts.most_common()}
        L.extend([f"## {title}", "", f"共 {len(cases)} 条。按类计数：" +
                  ("，".join(f"{CATEGORIES[c]} {n}" for c, n in counts.most_common()) or "无"), ""])
        for cat in CATEGORIES:
            group = [c for c in cases if cat in c["cats"]]
            if not group:
                continue
            L.extend([f"### {CATEGORIES[cat]}（{len(group)}）", "", f"改进方向：{IDEAS[cat]}", ""])
            L.extend(fmt(c) for c in group)
            L.append("")

    method, th, dcases = dup_part
    section(f"去重（{method}，阈值 {th:.3f}）", dcases,
            lambda c: f"- {c['kind']}，分数 {c['score']:.3f}：{_t(c['a'])} ↔ {_t(c['b'])}")
    if topic_part:
        name, tcases = topic_part
        section(f"主题检索（{name}，K={k}）", tcases,
                lambda c: f"- {c['kind']}，查询 {c['query']}，名次 {c['rank'] or '20 名外'}：{_t(c['doc'])}")
    if style_part:
        name, scases = style_part
        section(f"写法召回（{name}，K={k}）", scases,
                lambda c: f"- {c['kind']}，范文 {c['query']}，名次 {c['rank'] or '20 名外'}：{_t(c['doc'])}")
    return "\n".join(L), summary


def latest_results(folder: Path) -> Path | None:
    files = sorted(p for p in folder.glob("*.json") if re.match(r"\d{8}-\d{6}\.json$", p.name))
    return files[-1] if files else None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="列失败案例并按类归堆（标注不够数会拒绝）")
    ap.add_argument("--synthetic", action="store_true")
    ap.add_argument("--results", type=Path, help="run_eval 的结果 json，默认最新一份")
    ap.add_argument("--labels", type=Path)
    ap.add_argument("--pools", type=Path)
    ap.add_argument("--corpus", type=Path)
    ap.add_argument("--dup-method", help="去重用哪个相似度，默认 PR-AUC 最高的")
    ap.add_argument("--topic-config", help="主题检索用哪个配置，默认 nDCG@10 最高的")
    ap.add_argument("--style-config")
    ap.add_argument("--k", type=int, default=5)
    args = ap.parse_args(argv)

    if args.synthetic:
        folder, labels_path = E.SYNTH_OUT, args.labels or E.SYNTH_LABELS
        pools_path, corpus_path = args.pools or E.SYNTH_OUT / "pools.json", args.corpus or E.SYNTH_CORPUS
        gate = {"min_dup": 6, "min_topic": 2, "min_style": 1, "done_share": 0.0}
        print(E.SYNTH_BANNER, file=sys.stderr)
    else:
        folder, labels_path = E.RESULTS_DIR, args.labels or E.LABELS_PATH
        pools_path, corpus_path = args.pools or E.POOLS_PATH, args.corpus or E.CORPUS_PATH
        gate = {}
    E.configure_env(E.SYNTH_OUT / "embed_cache.sqlite3" if args.synthetic else None)

    if not pools_path.exists():
        print("✗ 还没有待标注池子，先运行 make_pools.py 和 run_eval.py。", file=sys.stderr)
        return 2
    pools = json.loads(pools_path.read_text(encoding="utf-8"))
    labels = E.load_labels(labels_path)
    ready = E.readiness(pools, labels, **gate)
    if not ready.ok:
        print("✗ " + ready.message, file=sys.stderr)
        return 2
    results_path = args.results or latest_results(folder)
    if not results_path or not results_path.exists():
        print("✗ 还没有评测结果，先运行 run_eval.py。", file=sys.stderr)
        return 2
    res = json.loads(results_path.read_text(encoding="utf-8"))
    if bool(res.get("synthetic")) != args.synthetic:
        print("✗ 结果文件和模式对不上（合成 / 真实）。", file=sys.stderr)
        return 2

    by_id = {r["id"]: r for r in E.load_corpus(corpus_path)}
    topic_meta = {q["id"]: q for q in pools["tasks"]["topic"]["queries"]}
    style_meta = {q["id"]: {"lang": by_id.get(q["doc"], {}).get("language")} for q in pools["tasks"]["style"]["queries"]}
    dup_part = dup_cases(res, by_id, args.dup_method)
    topic_part = ranking_cases("topic", res, labels, by_id, topic_meta, args.topic_config, args.k) \
        if res.get("topic", {}).get("configs") else None
    style_part = ranking_cases("style", res, labels, by_id, style_meta, args.style_config, args.k) \
        if res.get("style", {}).get("configs") else None
    md, summary = to_markdown(res, dup_part, topic_part, style_part, args.k)
    out = folder / f"failure_cases_{datetime.now().strftime('%Y%m%d-%H%M%S')}.md"
    out.write_text(md, encoding="utf-8")
    print(json.dumps({"synthetic": args.synthetic, "out": str(out), "results": str(results_path),
                      "by_category": summary}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
