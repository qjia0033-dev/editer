"""全文抓取 + 正文提取 + 分块。抓不到正文时回退用 RSS 摘要。"""
from __future__ import annotations
import logging

from .download import bounded_get
from .models import Article
from .config import settings

log = logging.getLogger("fetch")

try:
    import trafilatura
    _HAS_TRAFILATURA = True
except Exception:  # pragma: no cover
    _HAS_TRAFILATURA = False


def _chunk(text: str, size: int, overlap: int) -> list[str]:
    text = " ".join((text or "").split())
    if not text:
        return []
    if len(text) <= size:
        return [text]
    chunks, start = [], 0
    while start < len(text):
        end = start + size
        chunks.append(text[start:end])
        start = end - overlap
        if start < 0:
            start = 0
    return chunks


_UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15) "
       "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36")
_MAX_BYTES = 20 * 1024 * 1024  # 超大页面直接放弃（边下边数，超了就停）


def extract_text(content: bytes, url: str) -> str | None:
    """从已下载的网页里提正文（评测建语料时自己下载，再用同一套提取）。"""
    if not _HAS_TRAFILATURA or not content:
        return None
    try:
        return trafilatura.extract(content, url=url, include_comments=False, include_tables=False)
    except Exception as e:
        log.debug("正文提取失败 %s: %s", url, e)
        return None


def fetch_full_text(url: str, timeout: int) -> str | None:
    if not _HAS_TRAFILATURA or not url:
        return None
    try:
        # 自己下载才能用上配置里的超时（trafilatura.fetch_url 不收 timeout 参数）；超时是整次下载的总时长
        resp, content = bounded_get(url, headers={"User-Agent": _UA}, timeout=timeout, max_bytes=_MAX_BYTES)
        if resp.status_code != 200 or not content:
            return None
        return trafilatura.extract(content, url=resp.url, include_comments=False, include_tables=False)
    except Exception as e:
        log.debug("全文抓取失败 %s: %s", url, e)
        return None


def enrich(article: Article) -> Article:
    """给文章补全文 + 分块。失败回退摘要，保证不中断。"""
    cfg = settings.fetch
    body = None
    if cfg.get("full_text", True):
        body = fetch_full_text(article.url, int(cfg.get("timeout_seconds", 12)))
    if not body and cfg.get("fallback_to_summary", True):
        body = article.summary
    article.full_text = body or article.summary or article.title
    base_text = f"{article.title}. {article.full_text}"
    article.chunks = _chunk(
        base_text,
        int(cfg.get("chunk_chars", 800)),
        int(cfg.get("chunk_overlap", 100)),
    ) or [article.title]
    return article
