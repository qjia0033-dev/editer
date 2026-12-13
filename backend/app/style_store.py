"""风格向量库：导入风格样本，重写前生成风格画像 + 取高置信样本。"""
from __future__ import annotations
import json
import logging
import os
import re
import time
import threading

from . import embedding as emb
from .api_errors import ServiceError
from .fetch import enrich
from .ingest import fetch_source
from .models import Article, stable_id
from .retrieval import Doc, Filters, RetrievalEngine

log = logging.getLogger("style_store")


# ----------------------------- 风格画像（规则版，不调用 LLM） -----------------------------
_CJK_CHAR_RE = re.compile("[㐀-鿿豈-﫿]")
_LATIN_WORD_RE = re.compile(r"[a-z][a-z'\-]+")
_SENTENCE_SPLIT_RE = re.compile(r"[。．！？!?\n]+|\.\s+")
_PARA_SPLIT_RE = re.compile(r"\n{2,}")

# (英文名, 该类包含的标点字符)
_PUNCTUATION = [
    ("comma", "，,、"),
    ("period", "。."),
    ("question", "？?"),
    ("exclaim", "！!"),
    ("dash", "—–-"),
    ("colon", "：:"),
    ("semicolon", "；;"),
    ("ellipsis", "…"),
    ("quote", "“”‘’\"'《》「」"),
]

_EN_STOPWORDS = {
    "the", "a", "an", "and", "or", "but", "of", "to", "in", "on", "for", "with",
    "as", "at", "by", "from", "is", "are", "was", "were", "be", "been", "being",
    "it", "its", "this", "that", "these", "those", "you", "your", "we", "our",
    "they", "their", "he", "she", "his", "her", "not", "no", "do", "does", "did",
    "has", "have", "had", "will", "would", "can", "could", "should", "about",
    "into", "than", "then", "so", "if", "out", "up", "over", "more", "most",
    "such", "also", "just", "what", "which", "who", "when", "where", "how",
    "there", "here", "all", "any", "one", "may", "might",
}


def _detect_language(text: str) -> str:
    cjk = len(_CJK_CHAR_RE.findall(text or ""))
    latin = len(_LATIN_WORD_RE.findall((text or "").lower()))
    if cjk > latin:
        return "zh"
    if latin > 0:
        return "en"
    return "unknown"


def _split_sentences(text: str) -> list[str]:
    return [s.strip() for s in _SENTENCE_SPLIT_RE.split(text or "") if s.strip()]


def _split_paragraphs(text: str) -> list[str]:
    text = text or ""
    paras = [p.strip() for p in _PARA_SPLIT_RE.split(text) if p.strip()]
    if len(paras) <= 1:
        paras = [p.strip() for p in text.split("\n") if p.strip()]
    return paras or ([text.strip()] if text.strip() else [])


def _unit_len(segment: str, language: str) -> int:
    """中文按非空白字符数计，英文按词数计。"""
    if language == "en":
        return len(segment.split())
    return len(re.sub(r"\s", "", segment))


def _common_terms(bodies: list[str], top_n: int = 12) -> list[dict]:
    counts: dict[str, int] = {}
    for body in bodies:
        for tok in emb._tokenize(body):
            if len(tok) < 2 or tok.isdigit() or tok in _EN_STOPWORDS:
                continue
            counts[tok] = counts.get(tok, 0) + 1
    ranked = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    return [{"term": term, "count": count} for term, count in ranked[:top_n]]


def _opening_patterns(docs: list[dict], limit: int = 3) -> list[str]:
    out = []
    for doc in docs[:limit]:
        body = doc.get("full_text") or doc.get("summary") or doc.get("title") or ""
        sentences = _split_sentences(body)
        if not sentences:
            continue
        opening = sentences[0][:80].strip()
        if opening:
            out.append(opening)
    return out


def _tone_summary(language: str, avg_sentence_length: float,
                  punctuation_profile: dict) -> str:
    parts = [{"zh": "中文", "en": "英文", "unknown": "混合/未知语言"}[language]]
    if language == "en":
        pace = ("短句、节奏快" if avg_sentence_length < 14
                else "长句、信息密度高" if avg_sentence_length > 24 else "句长适中")
    else:
        pace = ("短句、节奏快" if avg_sentence_length < 22
                else "长句、信息密度高" if avg_sentence_length > 45 else "句长适中")
    parts.append(pace)
    pp = punctuation_profile
    if pp.get("question", 0) >= 3:
        parts.append("常用设问")
    if pp.get("dash", 0) >= 3:
        parts.append("常用破折号补充")
    if pp.get("exclaim", 0) >= 2:
        parts.append("偶有强调感叹")
    if pp.get("colon", 0) >= 3:
        parts.append("爱用冒号引出")
    return " · ".join(parts)


def _build_profile(docs: list[dict]) -> dict:
    """从一组风格样本文档算出风格画像（纯统计 + 规则）。"""
    bodies = [(d.get("full_text") or d.get("summary") or d.get("title") or "") for d in docs]
    joined = "\n\n".join(bodies)
    language = _detect_language(joined)

    sentences: list[str] = []
    paragraphs: list[str] = []
    for body in bodies:
        sentences.extend(_split_sentences(body))
        paragraphs.extend(_split_paragraphs(body))

    avg_sentence_length = (round(sum(_unit_len(s, language) for s in sentences) / len(sentences), 1)
                           if sentences else 0.0)
    avg_paragraph_length = (round(sum(_unit_len(p, language) for p in paragraphs) / len(paragraphs), 1)
                            if paragraphs else 0.0)

    denom = max(sum(len(b) for b in bodies), 1)
    punctuation_profile = {
        name: round(sum(joined.count(ch) for ch in chars) / denom * 1000, 2)
        for name, chars in _PUNCTUATION
    }

    return {
        "sample_count": len(docs),
        "language_hint": language,
        "avg_sentence_length": avg_sentence_length,
        "avg_paragraph_length": avg_paragraph_length,
        "punctuation_profile": punctuation_profile,
        "opening_patterns": _opening_patterns(docs),
        "common_terms": _common_terms(bodies),
        "tone_summary": _tone_summary(language, avg_sentence_length, punctuation_profile),
    }


def summarize_profile(profile: dict | None, lang: str = "zh") -> str:
    """把风格画像压成一行人类可读摘要，用于提示词 / 草稿质量 / 前端。"""
    if not profile:
        return ""
    terms = "、".join(t["term"] for t in (profile.get("common_terms") or [])[:5])
    sent = profile.get("avg_sentence_length")
    tone = profile.get("tone_summary", "")
    if lang == "en":
        unit = "words" if profile.get("language_hint") == "en" else "chars"
        bits = [
            f"{profile.get('sample_count', 0)} samples",
            f"avg sentence ~{sent} {unit}",
        ]
        if tone:
            bits.append(f"tone: {tone}")
        if terms:
            bits.append(f"frequent: {terms}")
        return " · ".join(bits)
    bits = [
        f"{profile.get('sample_count', 0)} 篇样本",
        f"平均句长约 {sent}",
    ]
    if tone:
        bits.append(f"语气：{tone}")
    if terms:
        bits.append(f"高频词：{terms}")
    return " · ".join(bits)


class StyleVectorStore:
    def __init__(self, path: str):
        self.path = path
        self._write_lock = threading.Lock()
        self.documents: dict[str, dict] = {}
        self.chunks: dict[str, dict] = {}
        self.embedding_version: str = emb.EMBEDDING_VERSION
        self._rev = 0  # 每次落盘 +1：检索层据此判断索引要不要重建
        # 旧实现存的是 round(score, 4)，检索层照做（score_round=4），排序和分数都不变
        self.retrieval = RetrievalEngine(
            "style", self._retrieval_docs,
            lambda: (self._rev, id(self.chunks), len(self.chunks), len(self.documents)),
            score_round=4)
        self._load()
        self._migrate_embeddings()

    def _load(self):
        if not os.path.exists(self.path):
            return
        with open(self.path, "r", encoding="utf-8") as f:
            data = json.load(f)
        self.documents = data.get("documents", {})
        self.chunks = data.get("chunks", {})
        # 旧文件没有这个字段 -> 视为 legacy，触发重建。
        self.embedding_version = data.get("embedding_version", "legacy")

    def _save(self, documents: dict, chunks: dict):
        """先落盘再公开这一批文档和分块，写入失败不污染库或检索缓存。"""
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        tmp = f"{self.path}.tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({
                    "documents": documents,
                    "chunks": chunks,
                    "embedding_version": self.embedding_version,
                }, f, ensure_ascii=False)
            os.replace(tmp, self.path)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)
        self.documents, self.chunks = documents, chunks
        self._rev += 1
        self.retrieval.invalidate()

    # ---- embedding 迁移 ----
    def _migrate_embeddings(self):
        """embedding 版本不一致时，用已存 chunk 文本重建向量；不删除任何风格样本。"""
        if self.embedding_version == emb.EMBEDDING_VERSION:
            return
        if not self.chunks:
            self.embedding_version = emb.EMBEDDING_VERSION
            if self.documents:
                self._save(self.documents, self.chunks)
            return
        log.warning("style_store.json embedding 版本 %s -> %s，开始重建向量（不动样本数据）",
                    self.embedding_version, emb.EMBEDDING_VERSION)
        self._backup_once()
        items = list(self.chunks.items())
        texts = [c.get("text", "") or "" for _, c in items]
        vectors = emb.embed_texts(texts)
        for (_, c), vec in zip(items, vectors):
            c["vector"] = vec.tolist()
        self.embedding_version = emb.EMBEDDING_VERSION
        self._save(self.documents, self.chunks)
        log.info("style_store.json 向量重建完成：%d 个 chunk，样本 %d 篇均保留",
                 len(items), len(self.documents))

    def _backup_once(self):
        if not os.path.exists(self.path):
            return
        backup = f"{self.path}.{self.embedding_version}.bak"
        if os.path.exists(backup):
            return
        try:
            with open(self.path, "r", encoding="utf-8") as src, \
                    open(backup, "w", encoding="utf-8") as dst:
                dst.write(src.read())
            log.info("已备份旧风格库到 %s", backup)
        except Exception as e:
            log.warning("备份旧风格库失败（继续迁移）：%s", e)

    def stats(self) -> dict:
        sources = sorted({doc.get("source", "") for doc in self.documents.values() if doc.get("source")})
        return {
            "documents": len(self.documents),
            "chunks": len(self.chunks),
            "sources": sources,
        }

    # ---- 风格画像 ----
    def _library_documents_raw(self, library_name: str) -> list[dict]:
        return [doc for doc in self.documents.values()
                if (doc.get("source") or "unknown") == library_name]

    def _chunk_count_for(self, library_name: str | None = None) -> int:
        if library_name is None:
            return len(self.chunks)
        count = 0
        for chunk in self.chunks.values():
            doc = self.documents.get(chunk.get("article_id", ""), {})
            if (doc.get("source") or "unknown") == library_name:
                count += 1
        return count

    def get_style_profile(self, library_name: str | None = None) -> dict:
        """生成风格画像。library_name=None 时跨全部库聚合。空库返回 {}。"""
        if library_name:
            docs = self._library_documents_raw(library_name)
        else:
            docs = list(self.documents.values())
        if not docs:
            return {}
        docs = sorted(docs, key=lambda doc: doc.get("created_at") or 0)
        profile = _build_profile(docs)
        profile["chunk_count"] = self._chunk_count_for(library_name)
        profile["library"] = library_name or "__all__"
        return profile

    def list_documents(self) -> list[dict]:
        chunk_counts: dict[str, int] = {}
        for chunk in self.chunks.values():
            article_id = chunk.get("article_id", "")
            chunk_counts[article_id] = chunk_counts.get(article_id, 0) + 1
        items = []
        for doc in self.documents.values():
            item = dict(doc)
            item.pop("full_text", None)
            item["chunks"] = chunk_counts.get(doc.get("id", ""), 0)
            items.append(item)
        return sorted(items, key=lambda item: item.get("created_at") or 0, reverse=True)

    def list_libraries(self) -> list[dict]:
        libraries: dict[str, dict] = {}
        for doc in self.list_documents():
            name = doc.get("source") or "unknown"
            item = libraries.setdefault(name, {
                "name": name,
                "documents": 0,
                "chunks": 0,
                "latest_created_at": 0,
                "samples": [],
            })
            item["documents"] += 1
            item["chunks"] += int(doc.get("chunks") or 0)
            item["latest_created_at"] = max(item["latest_created_at"], doc.get("created_at") or 0)
            if len(item["samples"]) < 3:
                item["samples"].append({
                    "id": doc.get("id", ""),
                    "title": doc.get("title", ""),
                    "url": doc.get("url", ""),
                    "summary": doc.get("summary", ""),
                    "chunks": doc.get("chunks", 0),
                })
        for name, item in libraries.items():
            item["profile"] = self.get_style_profile(name)
        return sorted(libraries.values(), key=lambda item: item["latest_created_at"], reverse=True)

    def list_library_documents(self, library_name: str) -> list[dict]:
        return [
            doc for doc in self.list_documents()
            if (doc.get("source") or "unknown") == library_name
        ]

    def get_document(self, document_id: str) -> dict | None:
        doc = self.documents.get(document_id)
        if not doc:
            return None
        item = dict(doc)
        item["chunks"] = sum(
            1 for chunk in self.chunks.values()
            if chunk.get("article_id") == document_id
        )
        item["chunk_texts"] = [
            chunk.get("text", "") for chunk in self.chunks.values()
            if chunk.get("article_id") == document_id
        ]
        return item

    def add_articles(self, articles: list[Article]) -> int:
        """同库重导替换此篇全部分块。跨库重名或 ID 冲突时整批停止。"""
        for article in articles:
            if not article.full_text or not article.chunks:
                enrich(article)
            if not (article.full_text or article.summary or article.title).strip() or not article.chunks:
                raise ValueError(f"风格样本没有正文：{article.url}")

        with self._write_lock:
            documents = self.documents.copy()
            by_url = {doc["url"]: aid for aid, doc in documents.items() if doc.get("url")}
            updates: dict[str, list[str]] = {}
            for article in articles:
                # 同一 URL 通过 RSS 和网页导入时可能有不同 ID，沿用库内 ID。
                aid = by_url.get(article.url, article.id)
                if article.id in documents and (aid != article.id or documents[article.id]["url"] != article.url):
                    raise ServiceError("范文编号与已有文章冲突，请检查来源", 409)
                existing = documents.get(aid)
                if existing and existing.get("source") != article.source:
                    raise ServiceError(f"《{existing['title']}》已在「{existing['source']}」库，请使用原库", 409)
                documents[aid] = {
                    "id": aid, "title": article.title, "url": article.url, "source": article.source,
                    "published_at": article.published_at, "summary": article.summary,
                    "full_text": article.full_text or article.summary or article.title,
                    "created_at": time.time(),
                }
                if article.url:
                    by_url[article.url] = aid
                updates[aid] = article.chunks

            chunks = {key: chunk for key, chunk in self.chunks.items() if chunk["article_id"] not in updates}
            for aid, texts in updates.items():
                vectors = emb.embed_texts(texts)
                for idx, (text, vector) in enumerate(zip(texts, vectors, strict=True)):
                    chunks[f"{aid}::{idx}"] = {
                        "article_id": aid, "text": text, "vector": vector.tolist(),
                        "created_at": documents[aid]["created_at"],
                    }
            self._save(documents, chunks)
            return len(updates)

    def import_feed(self, source: dict) -> int:
        articles = fetch_source(source)
        if not articles:
            raise ValueError("这个来源没有抓到文章")
        return self.add_articles(articles)

    def import_page(self, url: str, name: str) -> int:
        article = Article(id=stable_id(url), title=url, url=url, source=name)
        enrich(article)
        if not article.full_text or article.full_text == article.title:
            raise ValueError("这个网页没有抓到可用正文")
        return self.add_articles([article])

    # ---- 检索（走 app/retrieval，模式由 RETRIEVAL_MODE 决定；默认 hash = 原来的余弦排序）----
    def _retrieval_docs(self) -> list[Doc]:
        metas: dict[str, dict] = {}
        docs = []
        for key, chunk in list(self.chunks.items()):
            article_id = chunk["article_id"]
            meta = metas.get(article_id)
            if meta is None:
                doc = self.documents.get(article_id, {})
                body = doc.get("full_text") or doc.get("summary") or ""
                meta = metas[article_id] = {
                    "source": doc.get("source") or "",
                    "published_at": doc.get("published_at") or "",
                    "title": doc.get("title") or "",
                    "language": _detect_language(f"{doc.get('title') or ''} {body[:500]}"),
                }
            docs.append(Doc(id=key, text=chunk["text"], doc_id=article_id, meta=meta,
                            vector=chunk["vector"]))
        return docs

    def retrieve(self, query_text: str, top_k: int = 3, library: str | None = None, *,
                 endpoint: str = "style.search"):
        """返回 Retrieval（未写日志）。先按库过滤再排序取 topN，避免“先取全局 topN 再过滤导致空”。"""
        filters = Filters(source=library) if library else None
        return self.retrieval.retrieve(query_text, top_k, filters, endpoint=endpoint)

    def hits_as_dicts(self, result) -> list[dict]:
        """Retrieval -> 旧 search 的返回形状，外加 threshold_score。"""
        out = []
        for h in result.hits:
            doc = self.documents.get(h.doc_id, {})
            gate, _ = h.calibrated()
            out.append({
                "article_id": h.doc_id,
                "title": doc.get("title", ""),
                "url": doc.get("url", ""),
                "source": doc.get("source", ""),
                "score": h.score,
                "snippet": result.chunk_text(h)[:900],
                # 阈值 / 贴合度用的余弦（hash 模式下等于 score）；只给后端内部用，不进接口
                "threshold_score": h.score if gate is None else round(gate, 4),
            })
        return out

    def search_scored(self, query_text: str, top_k: int = 3, library: str | None = None, *,
                      endpoint: str = "style.search") -> list[dict]:
        """同 search，但每条多一个 threshold_score（贴合度 / 阈值用的余弦）。写一行检索日志。"""
        if not self.chunks:
            return []
        result = self.retrieve(query_text, top_k, library, endpoint=endpoint)
        out = self.hits_as_dicts(result)
        result.commit(extra={"threshold_on": result.threshold_on})
        return out

    def search(self, query_text: str, top_k: int = 3,
               library: str | None = None, *, endpoint: str = "style.search") -> list[dict]:
        return [{k: v for k, v in item.items() if k != "threshold_score"}
                for item in self.search_scored(query_text, top_k, library, endpoint=endpoint)]
