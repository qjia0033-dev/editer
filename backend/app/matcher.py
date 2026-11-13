"""选文引擎：召回（app/retrieval，模式看 RETRIEVAL_MODE）+ 关键词字面命中加成 + 块级最高分排序。

关键词加成在应用层完成（按逻辑检查报告 B4），不依赖向量库的混合检索。
排序和阈值用两种分：
- 排序：本模式的分（hash / dense 是余弦，bm25 / hybrid 是只看名次的相对分，重排后是 sigmoid）+ 字面加成；
  开了重排时，重排池子里的文章排在没进池子的前面。
- 阈值（min_score）：有绝对刻度的余弦（dense，没有就 hash；hash 模式下就是排序分）+ 字面加成。
返回的 score 是排序分，封顶 1.0。
每次召回写一行检索日志：候选、各路分数，以及加成和阈值过滤后最终返回的文章。
/filter 召回之后还要按来源、状态等再筛，它用 match_deferred，筛完再按真正返回的文章写日志。
"""
from __future__ import annotations
import re
from dataclasses import dataclass, field
from typing import Callable

from .config import settings
from .models import Article, Candidate
from .retrieval import log as retrieval_log


_CJK = re.compile("[㐀-鿿豈-﫿]")
SCORE_CAP = 1.0


def _keyword_hits(text: str, keywords: list[str]) -> list[str]:
    text_l = (text or "").lower()
    hits = []
    for kw in keywords:
        kw = kw.strip().lower()
        if not kw:
            continue
        # \b 对中文不成立（中文字符间没有 ASCII 词边界），CJK 关键词改用子串命中。
        if _CJK.search(kw):
            if kw in text_l:
                hits.append(kw)
        elif re.search(r"\b" + re.escape(kw) + r"\b", text_l):
            hits.append(kw)
    return hits


@dataclass
class MatchResult:
    """召回结果 + 还没写的检索日志。commit(final_ids, extra) 只能写一次。"""
    candidates: list[Candidate]
    _commit: Callable[[list[str] | None, dict | None], None]
    extra: dict = field(default_factory=dict)
    _done: bool = False

    def commit(self, final_ids: list[str] | None = None, extra: dict | None = None) -> None:
        if self._done:
            return
        self._done = True
        ids = [c.article.id for c in self.candidates] if final_ids is None else list(final_ids)
        self._commit(ids, {**self.extra, **(extra or {})})


def match_deferred(store, keywords: list[str], top_n: int | None = None,
                   min_score: float | None = None, endpoint: str = "/search") -> MatchResult:
    """同 match，但先不写检索日志：调用方定下最终交出去的文章后调 result.commit(ids, extra)。"""
    cfg = settings.match
    top_n = top_n or int(cfg.get("top_n", 25))
    min_score = cfg.get("min_score", 0.15) if min_score is None else min_score
    boost = float(cfg.get("keyword_boost", 0.1))

    query_text = " ".join(keywords)
    retrieval = None
    if hasattr(store, "retrieve"):
        retrieval = store.retrieve(query_text, top_n * 3, endpoint=endpoint)
        raw = store.hits_as_dicts(retrieval)
        threshold_on = retrieval.threshold_on
    else:  # Pinecone：检索在托管端做，这里只记日志
        raw = store.search(query_text, top_n * 3)
        threshold_on = "score"

    rows = []  # (候选, 阈值分, 排序分, 是否在重排池子里)
    for hit in raw:
        aid = hit["article_id"]
        art_dict = store.get_article(aid)
        if art_dict:
            article = Article(**{k: art_dict.get(k) for k in
                                 ("id", "title", "url", "source", "published_at",
                                  "summary", "full_text", "chunks")},
                              possible_duplicate_of=art_dict.get("possible_duplicate_of") or [])
        else:
            f = hit.get("fields", {})
            article = Article(id=aid, title=f.get("title", ""), url=f.get("url", ""),
                              source=f.get("source", ""), summary=f.get("text", ""))

        text_for_kw = f"{article.title} {article.summary} {hit.get('snippet','')}"
        hits = _keyword_hits(text_for_kw, keywords)
        bonus = boost * len(hits) if hits else 0.0
        rank_score = hit["score"] + bonus
        gate = hit.get("threshold_score")
        gate_score = (hit["score"] if gate is None else gate) + bonus

        is_dup = store.is_seen(aid)
        rows.append((Candidate(article=article, score=rank_score, matched_keywords=hits,
                               matched_snippet=hit.get("snippet", ""), is_duplicate=is_dup),
                     gate_score, rank_score, bool(hit.get("reranked"))))

    rows = [r for r in rows if r[1] >= min_score]
    # 稳定排序：同分保持召回顺序（hash 模式下和旧实现完全一样）
    rows.sort(key=lambda r: (r[3], r[2]), reverse=True)
    rows = rows[:top_n]
    final = []
    for cand, _, rank_score, _ in rows:
        cand.score = min(SCORE_CAP, rank_score)
        final.append(cand)
    extra = {"min_score": min_score, "keyword_boost": boost, "threshold_on": threshold_on,
             "final_scores": [round(c.score, 6) for c in final],
             "threshold_scores": [round(r[1], 6) for r in rows]}

    def commit(final_ids, merged_extra):
        if retrieval is not None:
            retrieval.commit(final_ids, merged_extra)
        else:
            retrieval_log.write({
                "endpoint": endpoint, "corpus": "articles", "mode": "pinecone", "effective_mode": "pinecone",
                "degraded": False, "rerank": False, "query": query_text, "filters": None, "k": top_n * 3,
                "candidates": [{"id": h.get("article_id"), "score": h.get("score"), "components": {}}
                               for h in raw],
                "final": final_ids, "extra": merged_extra,
            })

    return MatchResult(final, commit, extra)


def match(store, keywords: list[str], top_n: int | None = None,
          min_score: float | None = None, endpoint: str = "/search") -> list[Candidate]:
    result = match_deferred(store, keywords, top_n, min_score, endpoint)
    result.commit()
    return result.candidates
