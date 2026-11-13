"""外部搜索：Tavily / Brave 按主题搜外部文章 + Feedsearch 按网站找 RSS。

设计要点：
- 统一返回结构（title/url/snippet/source/published_at/provider），方便前端展示与导入候选池。
- 缺 key / 未配置 provider 时抛 ExternalSearchError(400)，由 HTTP 层提示去设置页配置，
  绝不假装搜索成功。
- 真实网络调用全部隔离异常，上游错误转成可读的 ExternalSearchError，绝不在错误信息里
  回显 Authorization / X-Subscription-Token 等密钥头。
"""
from __future__ import annotations

import logging
import re
from urllib.parse import urlparse

import requests

log = logging.getLogger("external_search")

TAVILY_URL = "https://api.tavily.com/search"
BRAVE_WEB_URL = "https://api.search.brave.com/res/v1/web/search"
BRAVE_NEWS_URL = "https://api.search.brave.com/res/v1/news/search"
FEEDSEARCH_URL = "https://feedsearch.dev/api/v1/search"

USER_AGENT = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15) "
              "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36")

TAVILY_TOPICS = {"general", "news", "finance"}
TIME_RANGES = {"day", "week", "month", "year"}
# Brave 用 freshness 参数表达时间范围。
_BRAVE_FRESHNESS = {"day": "pd", "week": "pw", "month": "pm", "year": "py"}

_TIMEOUT = 20


class ExternalSearchError(Exception):
    """对外可见的外部搜索错误。status_code 决定 HTTP 状态。"""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


def _domain(url: str) -> str:
    try:
        return (urlparse(url).netloc or "").lower().removeprefix("www.")
    except Exception:
        return ""


def _strip_html(text: str) -> str:
    return re.sub(r"<[^>]+>", "", text or "").strip()


def _safe_snippet(resp) -> str:
    """从响应体取一小段做错误提示，绝不包含请求头里的密钥。"""
    try:
        return " ".join((resp.text or "")[:200].split())
    except Exception:
        return ""


def _clamp_results(max_results) -> int:
    try:
        n = int(max_results)
    except (TypeError, ValueError):
        n = 10
    return max(1, min(n, 20))


def _normalize_time_range(time_range) -> str | None:
    tr = (time_range or "").strip().lower()
    return tr if tr in TIME_RANGES else None


# ----------------------------- Tavily -----------------------------
def search_tavily(api_key: str, query: str, topic: str = "general",
                  time_range=None, max_results: int = 10) -> dict:
    if topic not in TAVILY_TOPICS:
        topic = "general"
    payload = {
        "query": query,
        "topic": topic,
        "max_results": _clamp_results(max_results),
        "search_depth": "basic",
    }
    tr = _normalize_time_range(time_range)
    if tr:
        payload["time_range"] = tr
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    try:
        resp = requests.post(TAVILY_URL, json=payload, headers=headers, timeout=_TIMEOUT)
    except requests.RequestException as e:
        raise ExternalSearchError(f"Tavily 请求失败：{e}", 502)
    if resp.status_code in (401, 403):
        raise ExternalSearchError("Tavily 拒绝访问：API key 无效或权限不足，请到设置页检查。", 502)
    if resp.status_code == 429:
        raise ExternalSearchError("Tavily 触发限流（429），请稍后再试。", 502)
    if not resp.ok:
        raise ExternalSearchError(f"Tavily 返回错误（{resp.status_code}）：{_safe_snippet(resp)}", 502)
    try:
        data = resp.json() if resp.content else {}
    except ValueError:
        raise ExternalSearchError("Tavily 返回了无法解析的响应", 502)

    results = []
    for item in (data.get("results") or []):
        url = (item.get("url") or "").strip()
        if not url:
            continue
        results.append({
            "title": (item.get("title") or "").strip() or url,
            "url": url,
            "snippet": (item.get("content") or "").strip(),
            "source": _domain(url),
            "published_at": item.get("published_date"),
            "score": item.get("score"),
            "provider": "tavily",
        })
    return {
        "provider": "tavily",
        "topic": topic,
        "time_range": tr,
        "query": query,
        "answer": data.get("answer"),
        "results": results,
    }


# ----------------------------- Brave -----------------------------
def search_brave(api_key: str, query: str, topic: str = "general",
                 time_range=None, max_results: int = 10) -> dict:
    is_news = topic == "news"
    url = BRAVE_NEWS_URL if is_news else BRAVE_WEB_URL
    params = {"q": query, "count": _clamp_results(max_results)}
    tr = _normalize_time_range(time_range)
    if tr:
        params["freshness"] = _BRAVE_FRESHNESS[tr]
    headers = {
        "X-Subscription-Token": api_key,
        "Accept": "application/json",
        "User-Agent": USER_AGENT,
    }
    try:
        resp = requests.get(url, params=params, headers=headers, timeout=_TIMEOUT)
    except requests.RequestException as e:
        raise ExternalSearchError(f"Brave 请求失败：{e}", 502)
    if resp.status_code in (401, 403):
        raise ExternalSearchError("Brave 拒绝访问：API key 无效或权限不足，请到设置页检查。", 502)
    if resp.status_code == 429:
        raise ExternalSearchError("Brave 触发限流（429），请稍后再试。", 502)
    if not resp.ok:
        raise ExternalSearchError(f"Brave 返回错误（{resp.status_code}）：{_safe_snippet(resp)}", 502)
    try:
        data = resp.json() if resp.content else {}
    except ValueError:
        raise ExternalSearchError("Brave 返回了无法解析的响应", 502)

    if is_news:
        raw = data.get("results") or []
    else:
        raw = ((data.get("web") or {}).get("results")) or []

    results = []
    for item in raw:
        u = (item.get("url") or "").strip()
        if not u:
            continue
        meta = item.get("meta_url") or {}
        host = (meta.get("hostname") or _domain(u)).removeprefix("www.")
        results.append({
            "title": _strip_html(item.get("title") or "") or u,
            "url": u,
            "snippet": _strip_html(item.get("description") or ""),
            "source": host,
            "published_at": item.get("age") or item.get("page_age"),
            "score": None,
            "provider": "brave",
        })
    return {
        "provider": "brave",
        "topic": "news" if is_news else "general",
        "time_range": tr,
        "query": query,
        "answer": None,
        "results": results,
    }


# ----------------------------- 调度 -----------------------------
def external_search(provider: str, api_key: str, query: str, topic: str = "general",
                    time_range=None, max_results: int = 10) -> dict:
    """按 provider 搜外部文章。provider 未配置或缺 key 时抛 400。"""
    query = (query or "").strip()
    if not query:
        raise ExternalSearchError("请输入搜索关键词", 400)
    provider = (provider or "").strip().lower()
    topic = (topic or "general").strip().lower()
    if provider == "tavily":
        if not api_key:
            raise ExternalSearchError(
                "未配置 Tavily API key，请到设置页填写后再搜索。", 400)
        return search_tavily(api_key, query, topic, time_range, max_results)
    if provider == "brave":
        if not api_key:
            raise ExternalSearchError(
                "未配置 Brave Search API key，请到设置页填写后再搜索。", 400)
        return search_brave(api_key, query, topic, time_range, max_results)
    raise ExternalSearchError(
        "未配置外部搜索服务，请到设置页选择 Tavily 或 Brave 并填写 API key。", 400)


# ----------------------------- Feedsearch -----------------------------
def feed_search(site_url: str) -> dict:
    """按网站 URL 找 RSS/Atom/JSON feed（Feedsearch，免 key）。"""
    site_url = (site_url or "").strip()
    if not site_url:
        raise ExternalSearchError("请输入网站地址", 400)
    if not re.match(r"^https?://", site_url, re.IGNORECASE):
        site_url = "https://" + site_url
    params = {"url": site_url, "info": "true", "favicon": "false"}
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    try:
        resp = requests.get(FEEDSEARCH_URL, params=params, headers=headers, timeout=_TIMEOUT)
    except requests.RequestException as e:
        log.warning("Feedsearch request failed for %s: %s", site_url, e)
        raise ExternalSearchError(
            "Feedsearch 暂时不可用（网络连接失败）。可稍后再试，或直接在“来源管理”粘贴 RSS 地址添加来源。",
            502)

    body_head = ""
    try:
        body_head = (resp.text or "").lstrip()[:1].lower()
    except Exception:
        pass
    looks_html = body_head == "<" or "text/html" in (resp.headers.get("content-type") or "")
    if resp.status_code in (403, 503) or (not resp.ok and looks_html):
        # Feedsearch.dev 经常被上游 Cloudflare 人机校验拦截，回显原始 HTML 没意义。
        raise ExternalSearchError(
            f"Feedsearch 暂时不可用（被人机校验/反爬拦截，HTTP {resp.status_code}）。"
            "可稍后再试，或直接在“来源管理”粘贴 RSS 地址添加来源。", 502)
    if not resp.ok:
        raise ExternalSearchError(
            f"Feedsearch 返回错误（{resp.status_code}）：{_safe_snippet(resp)}", 502)
    try:
        data = resp.json() if resp.content else []
    except ValueError:
        raise ExternalSearchError(
            "Feedsearch 返回了无法解析的响应（可能被反爬拦截），可稍后再试或直接粘贴 RSS 地址。", 502)
    if not isinstance(data, list):
        data = []

    feeds = []
    for item in data:
        if not isinstance(item, dict):
            continue
        feed_url = (item.get("url") or "").strip()
        if not feed_url:
            continue
        feeds.append({
            "url": feed_url,
            "title": (item.get("title") or "").strip(),
            "site_name": (item.get("site_name") or "").strip(),
            "item_count": item.get("item_count"),
            "last_updated": item.get("last_updated"),
            "score": item.get("score"),
            "content_type": (item.get("content_type") or "").strip(),
            "is_podcast": bool(item.get("is_podcast")),
        })
    feeds.sort(key=lambda f: (f.get("score") if f.get("score") is not None else -1), reverse=True)
    return {"query": site_url, "count": len(feeds), "feeds": feeds}
