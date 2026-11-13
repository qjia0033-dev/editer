"""RSS/Atom 来源发现。

两条腿走路：
1. 网络搜索（DuckDuckGo）——能用就用，失败不抛给上层。
2. 行业来源推荐目录——按 query 关键词匹配常见可用 RSS，
   网络搜索不可用时仍能给出稳定的推荐结果。
"""
from __future__ import annotations
import time
from html.parser import HTMLParser
from urllib.parse import parse_qs, unquote, urljoin, urlparse

import feedparser
import requests

from .ingest import USER_AGENT


# 网络补充阶段的时间预算（秒）。内置推荐永远即时返回，网络搜索只在这点预算内补充。
WEB_SEARCH_BUDGET_SECONDS = 6.0   # 整个网络阶段（DuckDuckGo + 候选校验）的总上限
DDG_TIMEOUT_SECONDS = 5.0          # DuckDuckGo 单次请求超时，控制在 4-6 秒内
CANDIDATE_TIMEOUT_SECONDS = 4.0    # 校验单个候选 RSS 的超时，避免坏来源拖慢整体


class FeedDiscoveryError(ValueError):
    pass


class FeedLinkParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links: list[dict[str, str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]):
        if tag.lower() != "link":
            return
        data = {k.lower(): (v or "") for k, v in attrs}
        rel = data.get("rel", "").lower()
        kind = data.get("type", "").lower()
        href = data.get("href", "")
        if "alternate" not in rel or not href:
            return
        if kind in {"application/rss+xml", "application/atom+xml", "application/feed+json"}:
            self.links.append({
                "href": href,
                "title": data.get("title", ""),
                "type": kind,
            })


class SearchResultParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls: list[str] = []
        self._in_result = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]):
        if tag.lower() != "a":
            return
        data = {k.lower(): (v or "") for k, v in attrs}
        href = data.get("href", "")
        classes = data.get("class", "")
        if not href or "result__a" not in classes:
            return
        self.urls.append(_clean_search_url(href))


def _clean_search_url(href: str) -> str:
    if href.startswith("//"):
        href = "https:" + href
    parsed = urlparse(href)
    query = parse_qs(parsed.query)
    if "uddg" in query and query["uddg"]:
        return unquote(query["uddg"][0])
    return href


def _is_feed(url: str, timeout: float = 8) -> bool:
    try:
        response = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=timeout)
        response.raise_for_status()
    except requests.RequestException:
        return False
    parsed = feedparser.parse(response.content)
    return bool(parsed.entries)


def source_name_from_url(url: str) -> str:
    host = urlparse(url).netloc.lower().removeprefix("www.")
    return host.replace(".", "-") or "custom-source"


def _feed_link_rank(page_url: str, link: dict[str, str]) -> tuple[int, int, int, str]:
    """给 HTML 里声明的 feed 排序，优先文章主 feed，最后才考虑评论 feed。"""
    href = link.get("href", "")
    candidate = urljoin(page_url, href)
    parsed = urlparse(candidate)
    page = urlparse(page_url)
    path = parsed.path.lower()
    title = link.get("title", "").lower()
    is_comments = int("comment" in title or "/comments/" in path)
    same_host = int(parsed.netloc.lower() != page.netloc.lower())
    path_depth = path.count("/")
    return (is_comments, same_host, path_depth, candidate)


def discover_feed_url(url: str, timeout: float | None = None) -> str:
    """返回可解析的 RSS/Atom URL；找不到就直接报错。

    timeout=None 时沿用宽松默认（手动添加单个来源用）；网络搜索补充阶段会传入
    较短的 timeout，避免单个候选拖慢整体。
    """
    feed_timeout = timeout if timeout is not None else 8
    page_timeout = timeout if timeout is not None else 20
    if _is_feed(url, timeout=feed_timeout):
        return url

    response = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=page_timeout)
    response.raise_for_status()
    parser = FeedLinkParser()
    parser.feed(response.text)

    for link in sorted(parser.links, key=lambda item: _feed_link_rank(url, item)):
        candidate = urljoin(url, link.get("href", ""))
        if _is_feed(candidate, timeout=feed_timeout):
            return candidate

    raise FeedDiscoveryError("这个网站没有暴露可用的 RSS/Atom 来源")


def make_source(url: str, name: str | None, max_results: int, timeout: float | None = None) -> dict:
    feed_url = discover_feed_url(url, timeout=timeout)
    return {
        "name": (name or source_name_from_url(feed_url)).strip(),
        "url": feed_url,
        "max_results": max_results,
    }


# ----------------------------- 内置候选目录 -----------------------------
# 常见、长期可用的 RSS/Atom 直链。每条带主题标签，按 query 关键词匹配。
# 这些都是 RSS/Atom 直链，添加时 discover_feed_url 也能直接解析。
FALLBACK_CATALOG: list[dict] = [
    {"name": "techcrunch", "url": "https://techcrunch.com/feed/",
     "topics": ["tech", "startup", "ai", "business"],
     "blurb_zh": "科技与创投头条", "blurb_en": "Tech & startup headlines"},
    {"name": "the-verge", "url": "https://www.theverge.com/rss/index.xml",
     "topics": ["tech", "ai"],
     "blurb_zh": "科技与数码", "blurb_en": "Technology & gadgets"},
    {"name": "wired", "url": "https://www.wired.com/feed/rss",
     "topics": ["tech", "ai", "science"],
     "blurb_zh": "科技、AI 与科学", "blurb_en": "Tech, AI and science"},
    {"name": "ars-technica", "url": "https://feeds.arstechnica.com/arstechnica/index",
     "topics": ["tech", "science"],
     "blurb_zh": "深度科技报道", "blurb_en": "In-depth tech coverage"},
    {"name": "mit-tech-review", "url": "https://www.technologyreview.com/feed/",
     "topics": ["tech", "ai", "science"],
     "blurb_zh": "MIT 科技评论", "blurb_en": "MIT Technology Review"},
    {"name": "hacker-news", "url": "https://hnrss.org/frontpage",
     "topics": ["tech", "startup", "ai"],
     "blurb_zh": "Hacker News 首页", "blurb_en": "Hacker News front page"},
    {"name": "venturebeat", "url": "https://venturebeat.com/feed/",
     "topics": ["tech", "ai", "business", "startup"],
     "blurb_zh": "科技商业与 AI", "blurb_en": "Tech business & AI"},
    {"name": "engadget", "url": "https://www.engadget.com/rss.xml",
     "topics": ["tech"],
     "blurb_zh": "消费电子", "blurb_en": "Consumer technology"},
    {"name": "entrepreneur", "url": "https://www.entrepreneur.com/latest.rss",
     "topics": ["business", "startup"],
     "blurb_zh": "创业与经营", "blurb_en": "Entrepreneurship & business"},
    {"name": "forbes-business", "url": "https://www.forbes.com/business/feed/",
     "topics": ["business", "finance"],
     "blurb_zh": "福布斯商业", "blurb_en": "Forbes business"},
    {"name": "harvard-business-review", "url": "https://feeds.hbr.org/harvardbusiness",
     "topics": ["business", "marketing"],
     "blurb_zh": "哈佛商业评论", "blurb_en": "Harvard Business Review"},
    {"name": "business-insider", "url": "https://www.businessinsider.com/rss",
     "topics": ["business", "finance", "tech"],
     "blurb_zh": "商业内幕", "blurb_en": "Business Insider"},
    {"name": "inc", "url": "https://www.inc.com/rss.xml",
     "topics": ["startup", "business"],
     "blurb_zh": "Inc. 创业", "blurb_en": "Inc. startups & growth"},
    {"name": "marketwatch", "url": "http://feeds.marketwatch.com/marketwatch/topstories/",
     "topics": ["finance", "business"],
     "blurb_zh": "MarketWatch 头条", "blurb_en": "MarketWatch top stories"},
    {"name": "cnbc-business", "url": "https://www.cnbc.com/id/10001147/device/rss/rss.html",
     "topics": ["finance", "business"],
     "blurb_zh": "CNBC 商业", "blurb_en": "CNBC business"},
    {"name": "cnbc-finance", "url": "https://www.cnbc.com/id/10000664/device/rss/rss.html",
     "topics": ["finance"],
     "blurb_zh": "CNBC 财经", "blurb_en": "CNBC finance"},
    {"name": "economist-finance", "url": "https://www.economist.com/finance-and-economics/rss.xml",
     "topics": ["finance", "business"],
     "blurb_zh": "经济学人财经", "blurb_en": "The Economist finance"},
    {"name": "marketing-dive", "url": "https://www.marketingdive.com/feeds/news/",
     "topics": ["marketing", "business"],
     "blurb_zh": "营销行业动态", "blurb_en": "Marketing industry news"},
    {"name": "hubspot-marketing", "url": "https://blog.hubspot.com/marketing/rss.xml",
     "topics": ["marketing"],
     "blurb_zh": "HubSpot 营销", "blurb_en": "HubSpot marketing blog"},
    {"name": "search-engine-journal", "url": "https://www.searchenginejournal.com/feed/",
     "topics": ["marketing"],
     "blurb_zh": "SEO 与搜索营销", "blurb_en": "SEO & search marketing"},
    {"name": "adweek", "url": "https://www.adweek.com/feed/",
     "topics": ["marketing"],
     "blurb_zh": "广告与品牌", "blurb_en": "Advertising & brands"},
    {"name": "bbc-world", "url": "https://feeds.bbci.co.uk/news/world/rss.xml",
     "topics": ["world", "news"],
     "blurb_zh": "BBC 国际新闻", "blurb_en": "BBC world news"},
    {"name": "guardian-world", "url": "https://www.theguardian.com/world/rss",
     "topics": ["world", "news"],
     "blurb_zh": "卫报国际", "blurb_en": "The Guardian world"},
    {"name": "nyt-home", "url": "https://rss.nytimes.com/services/xml/rss/nyt/HomePage.xml",
     "topics": ["world", "news"],
     "blurb_zh": "纽约时报头条", "blurb_en": "NYT homepage"},
    {"name": "npr-news", "url": "https://feeds.npr.org/1001/rss.xml",
     "topics": ["world", "news"],
     "blurb_zh": "NPR 新闻", "blurb_en": "NPR news"},
    {"name": "al-jazeera", "url": "https://www.aljazeera.com/xml/rss/all.xml",
     "topics": ["world", "news"],
     "blurb_zh": "半岛电视台", "blurb_en": "Al Jazeera"},
    {"name": "science-daily", "url": "https://www.sciencedaily.com/rss/all.xml",
     "topics": ["science"],
     "blurb_zh": "科学日报", "blurb_en": "ScienceDaily"},
    {"name": "nature", "url": "http://feeds.nature.com/nature/rss/current",
     "topics": ["science"],
     "blurb_zh": "Nature 期刊", "blurb_en": "Nature journal"},
]

# 主题标签词表
_TAGS = {"ai", "tech", "startup", "business", "finance", "marketing", "world", "news", "science"}

# 同义词/关键词 → 主题标签。让 "artificial intelligence"、"vc"、"fintech" 等也能命中。
_SYNONYMS = {
    "ai": "ai", "a.i": "ai", "artificial": "ai", "intelligence": "ai", "llm": "ai",
    "llms": "ai", "ml": "ai", "machine": "ai", "genai": "ai", "openai": "ai",
    "chatgpt": "ai", "gpt": "ai", "agent": "ai", "agents": "ai",
    "人工智能": "ai", "大模型": "ai", "机器学习": "ai", "智能体": "ai",
    "tech": "tech", "technology": "tech", "gadget": "tech", "gadgets": "tech",
    "software": "tech", "hardware": "tech", "it": "tech", "developer": "tech",
    "科技": "tech", "技术": "tech", "软件": "tech", "硬件": "tech",
    "startup": "startup", "startups": "startup", "founder": "startup", "founders": "startup",
    "venture": "startup", "vc": "startup", "saas": "startup", "entrepreneur": "startup",
    "entrepreneurship": "startup", "seed": "startup", "yc": "startup",
    "创业": "startup", "创投": "startup", "创始人": "startup", "融资": "startup",
    "business": "business", "biz": "business", "company": "business", "companies": "business",
    "corporate": "business", "enterprise": "business", "management": "business",
    "leadership": "business", "strategy": "business", "ceo": "business",
    "商业": "business", "公司": "business", "企业": "business", "管理": "business",
    "finance": "finance", "financial": "finance", "money": "finance", "markets": "finance",
    "market": "finance", "stock": "finance", "stocks": "finance", "investing": "finance",
    "investment": "finance", "economy": "finance", "economic": "finance", "economics": "finance",
    "fintech": "finance", "crypto": "finance", "bitcoin": "finance", "banking": "finance",
    "trading": "finance", "wall": "finance",
    "财经": "finance", "金融": "finance", "经济": "finance", "市场": "finance",
    "股票": "finance", "投资": "finance", "银行": "finance", "加密": "finance",
    "marketing": "marketing", "seo": "marketing", "advertising": "marketing", "ads": "marketing",
    "ad": "marketing", "brand": "marketing", "branding": "marketing", "growth": "marketing",
    "social": "marketing", "content": "marketing", "ecommerce": "marketing",
    "营销": "marketing", "广告": "marketing", "品牌": "marketing", "增长": "marketing",
    "world": "world", "global": "world", "international": "world", "politics": "world",
    "geopolitics": "world", "war": "world",
    "国际": "world", "全球": "world", "政治": "world", "地缘": "world",
    "news": "news", "headlines": "news",
    "新闻": "news", "头条": "news",
    "science": "science", "research": "science", "space": "science", "climate": "science",
    "health": "science", "biotech": "science", "physics": "science", "energy": "science",
    "科学": "science", "研究": "science", "太空": "science", "气候": "science",
    "健康": "science", "生物科技": "science", "能源": "science",
}

# 没有命中任何主题时返回的通用热门来源（覆盖科技/商业/财经/国际）。
_DEFAULT_POPULAR = ["techcrunch", "the-verge", "forbes-business", "marketwatch",
                    "bbc-world", "hacker-news"]


def _tokenize(query: str) -> list[str]:
    out, current = [], []
    for ch in query.lower():
        if ch.isalnum():
            current.append(ch)
        elif current:
            out.append("".join(current))
            current = []
    if current:
        out.append("".join(current))
    return out


def _query_tags(query: str) -> tuple[set[str], set[str]]:
    tokens = set(_tokenize(query))
    lowered = query.lower()
    tags: set[str] = set()
    for token in tokens:
        if token in _TAGS:
            tags.add(token)
        mapped = _SYNONYMS.get(token)
        if mapped:
            tags.add(mapped)
    for keyword, mapped in _SYNONYMS.items():
        if len(keyword) > 1 and keyword in lowered:
            tags.add(mapped)
    return tags, tokens


def _to_candidate(entry: dict, max_results: int) -> dict:
    return {
        "name": entry["name"],
        "url": entry["url"],
        "max_results": max_results,
        "topics": list(entry.get("topics", [])),
        "blurb_zh": entry.get("blurb_zh", ""),
        "blurb_en": entry.get("blurb_en", ""),
        "page_url": entry["url"],
        "origin": "catalog",
    }


def fallback_sources(query: str, limit: int = 8, max_results: int = 25) -> list[dict]:
    """按 query 关键词在行业推荐目录里匹配候选；无命中则返回通用热门来源。"""
    tags, tokens = _query_tags(query)
    scored: list[tuple[int, int, dict]] = []
    for order, entry in enumerate(FALLBACK_CATALOG):
        topics = set(entry.get("topics", []))
        score = len(topics & tags)
        if entry["name"] in tokens or entry["name"].replace("-", "") in tokens:
            score += 3  # 直接点名某个来源
        if score > 0:
            scored.append((score, -order, entry))
    if scored:
        scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
        chosen = [entry for _, _, entry in scored]
    else:
        by_name = {entry["name"]: entry for entry in FALLBACK_CATALOG}
        chosen = [by_name[name] for name in _DEFAULT_POPULAR if name in by_name]
    return [_to_candidate(entry, max_results) for entry in chosen[:limit]]


def web_search_sources(
    query: str,
    limit: int = 8,
    max_results: int = 25,
    deadline: float | None = None,
) -> list[dict]:
    """用关键词搜索可能的网站，再对结果页做 RSS/Atom 发现。

    严格遵守 deadline（time.monotonic() 截止时刻）这一总时间预算：DuckDuckGo
    超时控制在 4-6 秒内；每个候选用更短的超时校验，预算用尽就停下，把剩余名额
    交给推荐目录。网络/SSL 失败时抛异常，由 discover_sources 统一处理；单个候选解析
    失败会被跳过，不影响整体。
    """
    if deadline is None:
        deadline = time.monotonic() + WEB_SEARCH_BUDGET_SECONDS

    remaining = deadline - time.monotonic()
    if remaining <= 0.5:
        raise TimeoutError("网络搜索时间预算已用尽")

    response = requests.get(
        "https://duckduckgo.com/html/",
        params={"q": f"{query} RSS feed"},
        headers={"User-Agent": USER_AGENT},
        timeout=min(DDG_TIMEOUT_SECONDS, remaining),
    )
    response.raise_for_status()

    parser = SearchResultParser()
    parser.feed(response.text)
    urls = []
    seen_pages = set()
    for url in parser.urls:
        if not url.startswith(("http://", "https://")):
            continue
        if url in seen_pages:
            continue
        seen_pages.add(url)
        urls.append(url)

    results = []
    seen_feeds = set()
    for url in urls[:16]:
        if len(results) >= limit:
            break
        remaining = deadline - time.monotonic()
        if remaining <= 0.8:
            break  # 预算用尽，剩下的交给推荐目录，绝不让用户干等
        try:
            source = make_source(
                url, None, max_results,
                timeout=min(CANDIDATE_TIMEOUT_SECONDS, remaining),
            )
        except Exception:
            continue  # 坏候选跳过，不让单个来源拖垮整体
        if source["url"] in seen_feeds:
            continue
        seen_feeds.add(source["url"])
        source["page_url"] = url
        source["origin"] = "web"
        source["topics"] = []
        results.append(source)
    return results


def discover_sources(query: str, limit: int = 8, max_results: int = 25) -> dict:
    """来源搜索的总编排：推荐目录优先，公开搜索作补充，网络失败不影响基础推荐。

    流程：
    1. 先用 fallback_sources 立即拿到行业推荐候选。
    2. 在严格时间预算内尝试公开搜索补充；超时/失败立刻放弃，不阻塞返回。
    3. 合并去重：推荐候选在前（稳定、可解释），公开搜索补充在后。

    返回 {sources, search_mode, web_error, web_count, fallback_count}。
    search_mode ∈ {"web", "web+fallback", "fallback"}。
    """
    text = (query or "").strip()
    if not text:
        raise FeedDiscoveryError("请输入要搜索的主题")

    limit = max(1, min(int(limit), 12))
    max_results = max(1, min(int(max_results), 100))

    # 1) 行业推荐：即时、稳定 —— 作为基础结果。
    fallback = fallback_sources(text, limit, max_results)

    # 2) 公开搜索：仅作补充，受 WEB_SEARCH_BUDGET_SECONDS 总预算约束。
    deadline = time.monotonic() + WEB_SEARCH_BUDGET_SECONDS
    web_error: str | None = None
    try:
        web_results = web_search_sources(text, limit, max_results, deadline=deadline)
    except Exception as e:  # 含 SSL EOF、连接失败、超时、预算用尽等
        web_results = []
        web_error = str(e) or e.__class__.__name__

    # 3) 合并去重：内置在前，网络补充在后。
    seen: set[str] = set()
    fb_clean: list[dict] = []
    for item in fallback:
        url = item.get("url")
        if not url or url in seen:
            continue
        seen.add(url)
        fb_clean.append(item)

    wb_clean: list[dict] = []
    for item in web_results:
        url = item.get("url")
        if not url or url in seen:
            continue
        seen.add(url)
        wb_clean.append(item)

    # 网络补充实际很少，全部保留；内置填满其余名额并排在最前面。
    wb_keep = wb_clean[:limit]
    fb_keep = fb_clean[:max(0, limit - len(wb_keep))]
    results = fb_keep + wb_keep

    web_count = len(wb_keep)
    fallback_count = len(fb_keep)
    if web_count and fallback_count:
        search_mode = "web+fallback"
    elif web_count:
        search_mode = "web"
    else:
        search_mode = "fallback"

    return {
        "sources": results[:limit],
        "search_mode": search_mode,
        "web_error": web_error,
        "web_count": web_count,
        "fallback_count": fallback_count,
    }
