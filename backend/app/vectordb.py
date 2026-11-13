"""向量库：三命名空间（候选池 / 收藏 / 兴趣画像）+ 精确去重。

两种后端，接口一致：
- LocalVectorStore：内存 + JSON 持久化，零外部依赖（默认）。
- PineconeVectorStore：Pinecone 托管 embedding + 检索（需密钥）。

去重策略（按逻辑检查报告 B1/B2）：用 article.id（由 guid/url 派生）做
精确匹配，避免对会过期的候选池做向量判重。
"""
from __future__ import annotations
import os
import json
import time
import logging
import threading
import numpy as np

from .config import settings
from .models import Article
from . import embedding as emb
from .retrieval import Doc, Filters, RetrievalEngine, detect_language

log = logging.getLogger("vectordb")


# ----------------------------- 本地后端 -----------------------------
class LocalVectorStore:
    def __init__(self, path: str):
        self.path = path
        self.candidates: dict[str, dict] = {}   # chunk_key -> {article_id, vector, text, ts}
        self.articles: dict[str, dict] = {}      # article_id -> article dict
        self.saved: dict[str, dict] = {}
        self.ignored: set[str] = set()
        self.profile: list[float] | None = None
        self.embedding_version: str = emb.EMBEDDING_VERSION
        # 后台采集任务和 HTTP 线程会并发写入，加可重入锁防止互相踩。
        self._lock = threading.RLock()
        self._rev = 0  # 每次落盘 +1：检索层据此判断索引要不要重建
        self.retrieval = RetrievalEngine(
            "articles", self._retrieval_docs,
            lambda: (self._rev, id(self.candidates), len(self.candidates), len(self.articles)))
        self._load()
        self._migrate_embeddings()

    # ---- 持久化 ----
    def _load(self):
        if os.path.exists(self.path):
            try:
                with open(self.path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                self.candidates = data.get("candidates", {})
                self.articles = data.get("articles", {})
                self.saved = data.get("saved", {})
                self.ignored = set(data.get("ignored", []))
                self.profile = data.get("profile")
                # 旧文件没有这个字段 -> 视为 legacy，触发重建。
                self.embedding_version = data.get("embedding_version", "legacy")
            except Exception as e:
                log.warning("加载本地库失败，重新开始: %s", e)

    def _save(self):
        self._rev += 1
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        tmp = f"{self.path}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({
                "candidates": self.candidates,
                "articles": self.articles,
                "saved": self.saved,
                "ignored": list(self.ignored),
                "profile": self.profile,
                "embedding_version": self.embedding_version,
            }, f, ensure_ascii=False)
        os.replace(tmp, self.path)  # 原子替换，避免写一半损坏数据

    # ---- embedding 迁移 ----
    def _migrate_embeddings(self):
        """检测到 embedding 版本不一致时，用已存的 chunk 文本重建向量。

        只重算向量字段，绝不删除候选/文章/收藏；迁移前先写一次备份文件。
        """
        if self.embedding_version == emb.EMBEDDING_VERSION:
            return
        if not self.candidates and self.profile is None:
            # 空库：没有要重建的东西，直接打上新版本号即可。
            self.embedding_version = emb.EMBEDDING_VERSION
            if self.articles or self.saved:
                self._save()
            return
        log.warning("store.json embedding 版本 %s -> %s，开始重建向量（不动文章数据）",
                    self.embedding_version, emb.EMBEDDING_VERSION)
        self._backup_once()
        items = list(self.candidates.items())
        texts = [c.get("text", "") or "" for _, c in items]
        vectors = emb.embed_texts(texts)
        for (_, c), vec in zip(items, vectors):
            c["vector"] = vec.tolist()
        self._rebuild_profile()
        self.embedding_version = emb.EMBEDDING_VERSION
        self._save()
        log.info("store.json 向量重建完成：%d 个候选块，文章 %d 篇、收藏 %d 篇均保留",
                 len(items), len(self.articles), len(self.saved))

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
            log.info("已备份旧向量库到 %s", backup)
        except Exception as e:
            log.warning("备份旧向量库失败（继续迁移）：%s", e)

    def _rebuild_profile(self):
        """用重建后的候选向量重算兴趣画像，保持与 _update_profile 一致的移动平均。"""
        by_article: dict[str, list] = {}
        for c in self.candidates.values():
            by_article.setdefault(c.get("article_id", ""), []).append(
                np.array(c["vector"], dtype=np.float32))
        profile = None
        for aid in self.saved:
            vecs = by_article.get(aid)
            if not vecs:
                continue
            art_vec = np.mean(vecs, axis=0)
            profile = art_vec if profile is None else 0.8 * profile + 0.2 * art_vec
        self.profile = profile.tolist() if profile is not None else None

    # ---- 去重 ----
    def is_seen(self, article_id: str) -> bool:
        return article_id in self.articles or article_id in self.saved or article_id in self.ignored

    # ---- 候选池 ----
    def add_candidates(self, articles: list[Article]):
        with self._lock:
            ttl_days = int(settings.vectordb.get("candidate_ttl_days", 30))
            self._evict_expired(ttl_days)
            for art in articles:
                self.articles[art.id] = art.to_dict()
                vecs = emb.embed_texts(art.chunks)
                for i, (chunk, v) in enumerate(zip(art.chunks, vecs)):
                    self.candidates[f"{art.id}::{i}"] = {
                        "article_id": art.id,
                        "vector": v.tolist(),
                        "text": chunk,
                        "ts": time.time(),
                    }
            self._save()

    def _evict_expired(self, ttl_days: int):
        if ttl_days <= 0:
            return
        cutoff = time.time() - ttl_days * 86400
        dead = [k for k, v in self.candidates.items() if v.get("ts", 0) < cutoff]
        for k in dead:
            self.candidates.pop(k, None)

    # ---- 检索（走 app/retrieval，模式由 RETRIEVAL_MODE 决定；默认 hash = 原来的余弦排序）----
    def _retrieval_docs(self) -> list[Doc]:
        metas: dict[str, dict] = {}
        docs = []
        for key, c in list(self.candidates.items()):
            aid = c["article_id"]
            meta = metas.get(aid)
            if meta is None:
                art = self.articles.get(aid) or self.saved.get(aid) or {}
                meta = metas[aid] = {
                    "source": art.get("source") or "",
                    "published_at": art.get("published_at") or "",
                    "title": art.get("title") or "",
                    "language": detect_language(f"{art.get('title') or ''} {art.get('summary') or ''}"),
                }
            docs.append(Doc(id=key, text=c["text"], doc_id=aid, meta=meta, vector=c["vector"]))
        return docs

    def retrieve(self, query_text: str, top_n: int, filters: Filters | None = None, *,
                 endpoint: str = "store.search"):
        """返回 Retrieval（未写日志）；调用方定下最终结果后调 .commit(final_ids)。"""
        return self.retrieval.retrieve(query_text, top_n, filters, endpoint=endpoint)

    @staticmethod
    def hits_as_dicts(result) -> list[dict]:
        """Retrieval -> 旧 search 的返回形状 {article_id, score, snippet}，外加阈值用的余弦和是否重排过。

        score 只管排序；threshold_score 是有绝对刻度的余弦（hash 模式下两者相同），阈值拿它比。
        """
        out = []
        for h in result.hits:
            gate, _ = h.calibrated()
            out.append({"article_id": h.doc_id, "score": h.score, "snippet": result.chunk_text(h)[:200],
                        "threshold_score": h.score if gate is None else gate, "reranked": h.reranked})
        return out

    def search(self, query_text: str, top_n: int, filters: Filters | None = None, *,
               endpoint: str = "store.search") -> list[dict]:
        """旧形状 {article_id, score, snippet}；写一行检索日志。"""
        result = self.retrieve(query_text, top_n, filters, endpoint=endpoint)
        out = [{k: v for k, v in item.items() if k not in ("threshold_score", "reranked")}
               for item in self.hits_as_dicts(result)]
        result.commit()
        return out

    def get_article(self, article_id: str) -> dict | None:
        return self.articles.get(article_id) or self.saved.get(article_id)

    def set_rewrite(self, article_id: str, rewrite: dict):
        with self._lock:
            updated = False
            if article_id in self.articles:
                self.articles[article_id]["rewrite"] = rewrite
                updated = True
            if article_id in self.saved:
                self.saved[article_id]["rewrite"] = rewrite
                updated = True
            if not updated:
                raise KeyError(article_id)
            self._save()

    # ---- 收藏 + 画像 + 负反馈 ----
    def save_article(self, article_id: str):
        with self._lock:
            art = self.articles.get(article_id)
            if art:
                self.saved[article_id] = art
                self._update_profile(article_id)
                self._save()

    def ignore_article(self, article_id: str):
        with self._lock:
            self.ignored.add(article_id)
            self._save()

    def _update_profile(self, article_id: str):
        """确认动作回流：用确认文章的向量更新兴趣画像（移动平均）。"""
        vecs = [np.array(c["vector"], dtype=np.float32)
                for c in self.candidates.values() if c["article_id"] == article_id]
        if not vecs:
            return
        art_vec = np.mean(vecs, axis=0)
        if self.profile is None:
            self.profile = art_vec.tolist()
        else:
            p = np.array(self.profile, dtype=np.float32)
            self.profile = (0.8 * p + 0.2 * art_vec).tolist()


# ----------------------------- Pinecone 后端 -----------------------------
class PineconeVectorStore:
    """用 Pinecone 托管 embedding 的 records API。结构与本地一致。

    注意：请确保 .env 里的 PINECONE_API_KEY 是你重置后的新 key。
    """
    def __init__(self):
        import requests
        self.requests = requests
        self.host = settings.pinecone_index_host.rstrip("/")
        self.key = settings.pinecone_api_key
        self.ns = settings.vectordb
        if not self.host or not self.key:
            raise RuntimeError("Pinecone 后端需要 PINECONE_API_KEY 和 PINECONE_INDEX_HOST")

    def _headers(self, ndjson=False):
        return {
            "Api-Key": self.key,
            "Content-Type": "application/x-ndjson" if ndjson else "application/json",
        }

    def is_seen(self, article_id: str) -> bool:
        # 简化：用 saved 命名空间的 id 精确查询
        url = f"{self.host}/records/namespaces/{self.ns['saved_namespace']}/search"
        body = {"query": {"top_k": 1, "id": article_id}}
        try:
            r = self.requests.post(url, headers=self._headers(), json=body, timeout=15)
            hits = r.json().get("result", {}).get("hits", [])
            return any(h.get("_id") == article_id for h in hits)
        except Exception:
            return False

    def add_candidates(self, articles: list[Article]):
        ns = self.ns["candidate_namespace"]
        url = f"{self.host}/records/namespaces/{ns}/upsert"
        lines = []
        for art in articles:
            for i, chunk in enumerate(art.chunks):
                rec = {"_id": f"{art.id}::{i}", "text": chunk,
                       "article_id": art.id, "title": art.title, "url": art.url,
                       "source": art.source}
                lines.append(json.dumps(rec, ensure_ascii=False))
        if not lines:
            return
        self.requests.post(url, headers=self._headers(ndjson=True),
                           data="\n".join(lines).encode("utf-8"), timeout=30)

    def search(self, query_text: str, top_n: int) -> list[dict]:
        ns = self.ns["candidate_namespace"]
        url = f"{self.host}/records/namespaces/{ns}/search"
        body = {"query": {"top_k": top_n * 3, "inputs": {"text": query_text}},
                "fields": ["article_id", "title", "url", "source", "text"]}
        r = self.requests.post(url, headers=self._headers(), json=body, timeout=20)
        hits = r.json().get("result", {}).get("hits", [])
        best: dict[str, dict] = {}
        for h in hits:
            f = h.get("fields", {})
            aid = f.get("article_id", h.get("_id"))
            score = float(h.get("_score", 0))
            if aid not in best or score > best[aid]["score"]:
                best[aid] = {"article_id": aid, "score": score,
                             "snippet": (f.get("text", "") or "")[:200], "fields": f}
        ranked = sorted(best.values(), key=lambda x: x["score"], reverse=True)
        return ranked[:top_n]

    def get_article(self, article_id: str) -> dict | None:
        return None  # Pinecone 路径下文章元数据随 hit 返回，这里简化

    def save_article(self, article_id: str):
        pass  # 可扩展：把记录从 candidate 拷到 saved 命名空间

    def ignore_article(self, article_id: str):
        pass

    def set_rewrite(self, article_id: str, rewrite: dict):
        raise RuntimeError("Pinecone 后端暂不支持本地保存重写结果")


def get_store():
    if settings.vector_backend == "pinecone":
        log.info("使用 Pinecone 向量后端")
        return PineconeVectorStore()
    log.info("使用本地向量后端（零依赖）")
    return LocalVectorStore(settings.local_store_path)
