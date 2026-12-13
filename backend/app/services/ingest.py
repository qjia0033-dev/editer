"""采集：解析信息源、执行采集、写回信息源配置。"""
from __future__ import annotations
import logging
import os
import threading
from contextlib import contextmanager
import yaml
from pathlib import Path

from .. import state
from ..api_errors import ServiceError
from ..config import settings
from ..fetch import enrich
from ..ingest import fetch_source_detailed
from ..models import Article
from ..retrieval.dedup import flag_duplicates
from ..source_health import friendly_error

log = logging.getLogger("ingest")


_source_lock = threading.Lock()


@contextmanager
def edit_sources():
    """在一次读改写内串行处理新增来源与绑定更新，写入成功前不动当前配置。"""
    with _source_lock:
        current = [dict(s) for s in settings.sources]
        yield current
        _write_sources(current)


def _write_sources(sources_list: list[dict]):
    config_path = Path(settings.config_path)
    data = dict(settings.yaml)
    expected = settings.yaml_snapshot
    data["sources"] = sources_list
    # 原子写：先写同目录临时文件再 os.replace，避免崩溃时损坏 clients.yaml。
    tmp = config_path.with_suffix(config_path.suffix + ".tmp")
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            yaml.safe_dump(data, f, allow_unicode=True, sort_keys=False)
            f.flush()
            os.fsync(f.fileno())
        if not config_path.is_file() or config_path.read_bytes() != expected:
            settings._yaml = None
            raise ServiceError("来源配置已被其他程序修改，请刷新后重新确认", 409)
        os.replace(tmp, config_path)
        settings._yaml = None
    finally:
        tmp.unlink(missing_ok=True)


def _resolve_ingest_sources(source_keys: list[str] | None) -> list[dict]:
    """把来源名/URL 列表解析成 settings.sources 里的来源 dict 列表。

    空列表 / None = 全部来源。给了 key 但一个都没匹配上 → ServiceError，避免
    “以为按来源采集、实际上一篇没采”这种静默失败。
    """
    all_sources = list(settings.sources)
    wanted = [k.strip() for k in (source_keys or []) if k and k.strip()]
    if not wanted:
        return all_sources
    wanted_set = set(wanted)
    selected = [
        source for source in all_sources
        if source.get("name") in wanted_set or source.get("url") in wanted_set
    ]
    if not selected:
        raise ServiceError("没有找到选择的采集来源，请刷新来源列表后重试", 400)
    return selected


def _perform_ingest(source_keys: list[str] | None = None, on_progress=None) -> dict:
    """采集核心逻辑：被 /ingest 和后台任务共用，支持按所选来源采集。

    逐个来源抓取并回写采集状态（成功/失败/计数/连续失败），可选上报进度。
    单个源失败不影响其他源（源级隔离）。返回里明确列出 selected_sources 与
    每个来源的 fetched/ingested/skipped/error/health，让前端看得懂这次采了什么。
    """
    selected_sources = _resolve_ingest_sources(source_keys)
    total = len(selected_sources)
    seen: set[str] = set()
    deduped: list[Article] = []
    per_source: list[dict] = []
    for index, src in enumerate(selected_sources):
        name = src.get("name", "")
        if on_progress:
            on_progress(index, total, f"采集 {name or 'unknown'}")
        state.source_health.record_attempt(src)
        articles, error = fetch_source_detailed(src)
        if error:
            # 原始报错（含 SSL/urlopen 等）只进内部健康记录与日志；返回给前端的
            # 用友好文案，避免在采集结果/战情室里泄露技术细节。
            state.source_health.record_failure(src, error)
            per_source.append({
                "name": name, "url": src.get("url", ""), "ok": False,
                "fetched": 0, "ingested": 0, "skipped": 0,
                "error": friendly_error(error),
                "health": state.source_health.get(src).get("status"),
            })
            continue
        state.source_health.record_success(src, len(articles))
        # 批内去重（跨来源也只算一次），并统计该来源真正新增了多少。
        batch_new = 0
        for art in articles:
            if art.id in seen:
                continue
            seen.add(art.id)
            deduped.append(art)
            if not state.store.is_seen(art.id):
                batch_new += 1
        per_source.append({
            "name": name, "url": src.get("url", ""), "ok": True,
            "fetched": len(articles), "ingested": batch_new,
            "skipped": len(articles) - batch_new, "error": None,
            "health": state.source_health.get(src).get("status"),
        })

    fresh = [a for a in deduped if not state.store.is_seen(a.id)]
    for a in fresh:
        a.source_kind = "rss"
        enrich(a)
    possible_duplicates = flag_possible_duplicates(fresh)
    state.store.add_candidates(fresh)
    if on_progress:
        on_progress(total, total, "完成")
    selected_names = [src.get("name", "") for src in selected_sources]
    return {
        "ingested": len(fresh),
        "skipped_seen": len(deduped) - len(fresh),
        "selected_sources": selected_names,
        "all_sources": not (source_keys or []),
        "source": "全部来源" if not (source_keys or []) else "、".join(selected_names),
        "sources": per_source,
        "possible_duplicates": possible_duplicates,
    }


def _existing_articles() -> list[dict]:
    seen: dict[str, dict] = {}
    for article in list(getattr(state.store, "articles", {}).values()) + list(getattr(state.store, "saved", {}).values()):
        if article.get("id"):
            seen.setdefault(article["id"], article)
    return list(seen.values())


def flag_possible_duplicates(articles: list[Article]) -> int:
    """入库前给疑似重复的文章打标记（只标记不丢弃）。出错只记日志，不影响采集。"""
    if not articles:
        return 0
    try:
        return flag_duplicates(articles, _existing_articles())
    except Exception as e:
        log.warning("语义去重失败（文章照常入库）：%s", e)
        return 0
