"""采集：从多个 RSS 源拉文章，统一成 Article。单个源失败不影响其他源。"""
from __future__ import annotations
import logging
import os
from datetime import datetime, timezone
import feedparser

from .download import bounded_get
from .models import Article, stable_id

log = logging.getLogger("ingest")

# 部分站点（Forbes/CNBC 等）会拒绝非浏览器请求，带上常规 UA
USER_AGENT = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15) "
              "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36")
# 单个源的下载总时长（秒）。feedparser 自己联网没有超时，坏源会把整次采集卡住，所以先自己下载
INGEST_TIMEOUT = float(os.getenv("INGEST_TIMEOUT_SECONDS", "20") or 20)
_MAX_FEED_BYTES = 20 * 1024 * 1024  # 正常 RSS 远小于这个


def _download_feed(url: str):
    """带超时下载 RSS，再交给 feedparser 解析。非 http(s) 地址（本地文件）直接解析。"""
    if not url.lower().startswith(("http://", "https://")):
        return feedparser.parse(url, agent=USER_AGENT)
    resp, content = bounded_get(url, headers={"User-Agent": USER_AGENT}, timeout=INGEST_TIMEOUT,
                                max_bytes=_MAX_FEED_BYTES)
    if resp.status_code >= 400:
        raise RuntimeError(f"HTTP {resp.status_code}")
    headers = {k.lower(): v for k, v in resp.headers.items()}
    headers["content-location"] = resp.url  # 相对链接按最终地址解析，和直接 parse(url) 一致
    return feedparser.parse(content, response_headers=headers)


def _parse_date(entry) -> str | None:
    for key in ("published_parsed", "updated_parsed"):
        t = entry.get(key)
        if t:
            try:
                return datetime(*t[:6], tzinfo=timezone.utc).isoformat()
            except Exception:
                pass
    return None


def fetch_source_detailed(source: dict) -> tuple[list[Article], str | None]:
    """抓取单个源，返回 (文章列表, 错误信息)。

    错误信息用于来源健康记录：能区分“真失败”（网络异常 / 解析失败）和
    “空 feed”（不算错误，error=None）。源级隔离：异常不抛给上层。
    """
    name = source.get("name", "unknown")
    url = source.get("url", "")
    max_results = int(source.get("max_results", 25))
    try:
        feed = _download_feed(url)
    except Exception as e:  # 源级隔离
        log.warning("源 %s 抓取异常: %s", name, e)
        return [], f"抓取异常：{e}"
    return articles_from_feed(feed, name, max_results)


def articles_from_feed(feed, name: str, max_results: int) -> tuple[list[Article], str | None]:
    """feedparser 解析结果 -> (文章列表, 错误信息)。评测建语料自己下载 RSS 后也用它。"""
    entries = list(getattr(feed, "entries", None) or [])
    if not entries:
        if getattr(feed, "bozo", False):
            reason = getattr(feed, "bozo_exception", "") or "未知错误"
            log.warning("源 %s 解析失败: %s", name, reason)
            return [], f"解析失败：{reason}"
        return [], None  # 真·空 feed，不当作失败

    articles: list[Article] = []
    for entry in entries[:max_results]:
        link = entry.get("link", "")
        guid = entry.get("id", "") or entry.get("guid", "")
        if not link and not guid:
            continue
        summary = entry.get("summary", "") or entry.get("description", "")
        articles.append(
            Article(
                id=stable_id(link, guid),
                title=(entry.get("title", "") or "").strip(),
                url=link,
                source=name,
                published_at=_parse_date(entry),
                summary=_strip_html(summary),
            )
        )
    return articles, None


def fetch_source(source: dict) -> list[Article]:
    """向后兼容的薄封装：只返回文章列表（沿用旧行为）。"""
    return fetch_source_detailed(source)[0]


def _strip_html(text: str) -> str:
    """去标签，再把实体还原成字符。有的源（Business Today、Malay Mail）摘要里的实体被转义了两次，
    feedparser 解一次后还剩 &#8230; / &mdash; 这样的字面量。"""
    import html
    import re
    return html.unescape(re.sub(r"<[^>]+>", "", text or "")).strip()


def ingest_all(sources: list[dict]) -> list[Article]:
    seen: set[str] = set()
    out: list[Article] = []
    for src in sources:
        for art in fetch_source(src):
            if art.id in seen:  # 批内去重（修复原 blueprint A8）
                continue
            seen.add(art.id)
            out.append(art)
    log.info("采集完成：%d 篇（来自 %d 个源）", len(out), len(sources))
    return out
