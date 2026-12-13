"""BMI 编辑部工作流：LangGraph 状态图。

    读文章 → 查重（必要时由编辑确认）→ 检索风格 → 改写 → 数字核对 → 人工审稿 → 可选 WordPress 发布

每一步的状态都存进检查点（app/db.py 的 checkpointer），所以：
- 人工节点用 interrupt() 停下，等编辑在工作台拍板后用 Command(resume=...) 接着跑；
- 改写、发布遇到临时故障（模型超时、连不上）按 RetryPolicy 自动重试；
- 重试用完还失败，运行停在出错的那一步，人点「重试」就从这一步的检查点重跑，前面的步骤不重做；
- 服务重启后，检查点还在，同样可以从断点继续。

节点只做编排，具体业务都调用已有代码：查重结果来自采集时的 retrieval/dedup.py，
风格样例来自 services/style.py，改写和数字核对来自 services/rewrite.py，审核写进 draft_store，
发布走 routers/publish.py（含审核关卡和防重复）。
"""
from __future__ import annotations

import logging
import os
from typing import Any, TypedDict

from fastapi import HTTPException
from langgraph.graph import END, START, StateGraph
from langgraph.types import RetryPolicy, interrupt

from .. import faults, state as app_state
from ..api_errors import ServiceError
from ..draft_store import RevisionConflict, check_revision
from ..llm.errors import LLMRateLimited, LLMTimeout, LLMUnavailable
from . import events

log = logging.getLogger("workflow")

# 风格匹配置信度低于这个值，审核页会提示「风格样例不够像」
LOW_STYLE_CONFIDENCE = float(os.getenv("WORKFLOW_LOW_STYLE_CONFIDENCE", "0.35"))
_TRANSIENT_LLM = (LLMTimeout, LLMUnavailable, LLMRateLimited)


class TransientError(Exception):
    """临时故障：LangGraph 会按 RetryPolicy 自动重试这一步。en 是给英文界面的一句说明。"""

    def __init__(self, message: str, *, en: str = ""):
        super().__init__(message)
        self.en = en


class StepFailed(Exception):
    """这一步做不下去，重试也没用（比如结构校验两次都不过、文章不存在）：停下等人处理。"""

    def __init__(self, message: str, *, en: str = ""):
        super().__init__(message)
        self.en = en


class EditorialState(TypedDict, total=False):
    run_id: str
    article_id: str
    options: dict            # output_language / publish_platform / publish_mode / style_library / instruction 等
    article: dict            # 文章摘要：id、标题、链接、来源、语种
    duplicates: list         # 采集时标出的疑似重复
    duplicate_decision: str  # continue / stop
    style_ctx: dict          # 风格检索结果，原样交给改写
    style: dict              # 给人看的摘要：状态、置信度、用到的样例
    draft_id: str
    checks: dict             # 数字核对、事实锚点、提示词版本、模型
    attention: list          # 审核时要重点看的地方（中文）
    attention_en: list       # 同上，英文
    review: dict             # decision / by / note / score / revision
    publish: dict
    outcome: str             # dropped / rejected / approved / published


def retry_policy() -> RetryPolicy:
    return RetryPolicy(
        max_attempts=max(1, int(os.getenv("WORKFLOW_MAX_ATTEMPTS", "3"))),
        initial_interval=float(os.getenv("WORKFLOW_RETRY_INTERVAL", "2.0")),
        backoff_factor=2.0,
        max_interval=30.0,
        jitter=False,
        retry_on=lambda e: isinstance(e, TransientError),
    )


def _source_text(article: dict) -> str:
    return article.get("full_text") or article.get("summary") or article.get("title") or ""


# ------------------------------------------------------------------ 节点
def load_article(s: EditorialState) -> dict:
    events.emit(s["run_id"], "load_article", "start", "读取文章", en="Loading article")
    article = app_state.store.get_article(s["article_id"])
    if not article:
        raise StepFailed("文章不存在，可能已经被清理", en="Article not found; it may have been cleaned up")
    summary = {"id": article.get("id", ""), "title": article.get("title", ""), "url": article.get("url", ""),
               "source": article.get("source", ""), "chars": len(_source_text(article)),
               "words": len(_source_text(article).split())}
    events.emit(s["run_id"], "load_article", "done", f"《{summary['title'][:40]}》，正文 {summary['chars']} 字",
                en=f"“{summary['title'][:60]}”, {summary['words']} words")
    return {"article": summary}


def check_duplicates(s: EditorialState) -> dict:
    article = app_state.store.get_article(s["article_id"]) or {}
    dups = list(article.get("possible_duplicate_of") or [])[:5]
    # 给人看的：补上疑似重复那篇的标题
    for d in dups:
        other = app_state.store.get_article(d.get("id", "")) or {}
        d.setdefault("title", other.get("title", ""))
    if dups:
        events.emit(s["run_id"], "check_duplicates", "flag", f"采集时标出 {len(dups)} 篇疑似重复，交给编辑确认",
                    {"duplicates": dups}, en=f"{len(dups)} possible duplicate(s) flagged at ingest; asking an editor")
    else:
        events.emit(s["run_id"], "check_duplicates", "done", "没有疑似重复", en="No duplicates")
    return {"duplicates": dups}


def duplicate_gate(s: EditorialState) -> dict:
    """人工节点：疑似重复时先问编辑要不要继续写，免得白花模型费用。"""
    answer = interrupt({"type": "duplicate", "question": "这篇和库里的文章很像，还要继续改写吗？",
                        "duplicates": s.get("duplicates", [])})
    decision = (answer or {}).get("decision")
    if decision not in ("continue", "stop"):
        raise StepFailed("重复确认只能选「继续」或「不写了」", en="Duplicate check accepts only continue or stop")
    by = (answer or {}).get("by", "")
    if decision == "continue":
        events.emit(s["run_id"], "duplicate_gate", "decision", "编辑确认继续改写", {"by": by},
                    en=f"{by or 'Editor'} chose to rewrite anyway")
    else:
        events.emit(s["run_id"], "duplicate_gate", "decision", "编辑判定重复，不写了", {"by": by},
                    en=f"{by or 'Editor'} marked it as a duplicate; skipped")
    out: dict[str, Any] = {"duplicate_decision": decision}
    if decision == "stop":
        out["outcome"] = "dropped"
    return out


def retrieve_style(s: EditorialState) -> dict:
    from ..services.style import _resolve_style, require_style_library
    opts = s.get("options") or {}
    use_style = opts.get("use_style", True)
    library = opts.get("style_library")
    if use_style and library is not None:
        require_style_library(library)
    article = app_state.store.get_article(s["article_id"]) or {}
    with faults.active(s["run_id"]):
        if use_style and faults.peek("empty_retrieval"):
            ctx = {"examples": [], "status": "empty", "confidence": 0.0, "profile": {},
                   "diagnostics": {"injected": True}}
        else:
            ctx = _resolve_style(_source_text(article), use_style, int(opts.get("style_top_k") or 3),
                                 library, float(opts.get("style_min_score") or 0.18))
    examples = [{"article_id": e.get("article_id", ""), "title": e.get("title", ""), "url": e.get("url", ""),
                 "score": e.get("score")} for e in ctx.get("examples") or []]
    style = {"library": library, "status": ctx.get("status", ""), "confidence": float(ctx.get("confidence") or 0.0),
             "examples": examples, "best_score": (ctx.get("diagnostics") or {}).get("best_score")}
    if not use_style:
        events.emit(s["run_id"], "retrieve_style", "done", "本篇不使用风格库", style,
                    en="House style disabled for this story")
    elif examples:
        events.emit(s["run_id"], "retrieve_style", "done",
                    f"找到 {len(examples)} 篇风格样例，置信度 {style['confidence']:.2f}", style,
                    en=f"Found {len(examples)} house-style example(s), confidence {style['confidence']:.2f}")
    else:
        events.emit(s["run_id"], "retrieve_style", "flag",
                    f"没有找到够像的风格样例（{style['status']}），照常改写，审核时重点看风格", style,
                    en=f"No close house-style example ({style['status']}); rewriting anyway, reviewer should check tone")
    return {"style_ctx": ctx, "style": style}


def latest_drafts() -> dict[str, dict]:
    """DraftStore.list 按最近修改时间倒排，同一来稿只使用第一条。"""
    latest = {}
    for draft in app_state.draft_store.list():
        if draft.get("article_id"):
            latest.setdefault(draft["article_id"], draft)
    return latest


def _existing_draft(article_id: str) -> dict | None:
    return latest_drafts().get(article_id)


def _target_length(article: dict, lang: str) -> str:
    """改写稿的目标篇幅跟着原文走：原文的 0.6–1.15 倍。

    指令要求保留原文每一个事实，固定区间（比如 250–450 词）遇到 600 多词的原文就互相打架，
    模型只能二选一，结构校验必然失败（2026-11-13 真实模型试跑里就出过）。
    原文和稿子不是同一种语言时（中英互译），交给后端按体裁自动定。
    """
    import re
    text = _source_text(article)
    cjk = len(re.findall(r"[\u4e00-\u9fff]", text)) > len(text) * 0.2
    if lang == "en" and not cjk:
        n = len(text.split())
        return f"{max(120, round(n * 0.6))}-{max(250, round(n * 1.15))} words"
    if lang == "zh" and cjk:
        n = len(re.sub(r"\s", "", text))
        return f"{max(200, round(n * 0.6))}-{max(400, round(n * 1.15))} 中文字符"
    return "auto"


_LLM_EN = {LLMTimeout: "model timed out", LLMUnavailable: "model service unreachable",
           LLMRateLimited: "model rate-limited"}


def generate(s: EditorialState) -> dict:
    """改写：调用已有的单篇改写（含 JSON 结构校验、数字核对、校验不过自动重做一次），生成草稿进审核队列。"""
    from ..schemas.rewrite import RewriteReq, StructuredDraftReq
    from ..services.articles import _has_rewrite
    from ..services.rewrite import _perform_single_rewrite

    run_id, article_id = s["run_id"], s["article_id"]
    # 幂等：上次已经生成过草稿（比如生成完、写检查点之前服务被打断），直接接着用，不重复花钱
    if _has_rewrite(article_id):
        existing = _existing_draft(article_id)
        if existing:
            if existing.get("status") != "draft":
                raise StepFailed("已有稿件已审核，请停止流程并到「审核发布」查看。",
                                 en="Stop this run and open the reviewed draft in Review & publish.")
            events.emit(run_id, "generate", "done", "这篇文章已经有草稿，直接接着用", {"draft_id": existing["id"]},
                        en="A draft already exists for this article; reusing it")
            return {"draft_id": existing["id"]}
        raise StepFailed("这篇文章已经改写过，但找不到对应草稿", en="Article was rewritten before but its draft is missing")
    opts = s.get("options") or {}
    lang = opts.get("output_language") or "zh"
    instruction = opts.get("instruction") or (
        "Rewrite this as an English business news article for small and medium business owners in Malaysia. "
        "Keep every fact, figure, name and quote from the source; add nothing that is not in the source."
        if lang == "en" else "写成一篇中文商业新闻稿，保留事实，不新增原文没有的信息。")
    req = RewriteReq(article_id=article_id, use_style=opts.get("use_style", True), instruction=instruction,
                     style_top_k=int(opts.get("style_top_k") or 3),
                     style_min_score=float(opts.get("style_min_score") or 0.18),
                     style_library=opts.get("style_library"),
                     structured=StructuredDraftReq(output_language=lang,
                                                   length=_target_length(app_state.store.get_article(article_id) or {}, lang)))
    events.emit(run_id, "generate", "attempt", "调用模型改写", en="Calling the model to rewrite")
    try:
        with faults.active(run_id):
            result = _perform_single_rewrite(req, style_ctx=s.get("style_ctx"))
    except ServiceError as e:
        cause = e.__cause__
        if isinstance(cause, _TRANSIENT_LLM):
            what = _LLM_EN.get(type(cause), "temporary model failure")
            events.emit(run_id, "generate", "retry", f"临时故障：{e}", en=f"Transient failure: {what}")
            raise TransientError(str(e), en=what) from e
        en = ("Model output failed validation even after one re-ask" if "校验" in str(e)
              else "Rewrite failed")
        events.emit(run_id, "generate", "error", str(e), en=en)
        raise StepFailed(str(e), en=en) from e
    draft = result.get("draft") or {}
    events.emit(run_id, "generate", "done", f"草稿已生成：《{(draft.get('title') or '')[:40]}》",
                {"draft_id": draft.get("id", "")}, en=f"Draft ready: “{(draft.get('title') or '')[:60]}”")
    return {"draft_id": draft.get("id", "")}


def validate(s: EditorialState) -> dict:
    """把审核要看的信号整理出来。所有稿子都要人工审核，这一步只决定提示什么。"""
    draft = app_state.draft_store.get(s["draft_id"]) or {}
    quality = draft.get("quality") or {}
    checks = {
        "numbers_in_source": quality.get("numbers_in_source", 0),
        "numbers_in_draft": quality.get("numbers_in_draft", 0),
        "dropped_numbers": quality.get("dropped_numbers", []),
        "fact_anchor_count": quality.get("fact_anchor_count", 0),
        "reasked_reason": quality.get("reasked_reason", ""),
        "fact_anchors": list((draft.get("structured") or {}).get("fact_anchors") or [])[:12],
        "prompt_version": draft.get("prompt_version", ""),
        "model": draft.get("model", ""),
    }
    attention, attention_en = [], []

    def flag(zh: str, en: str) -> None:
        attention.append(zh)
        attention_en.append(en)

    if s.get("duplicates"):
        n = len(s["duplicates"])
        flag(f"采集时标出 {n} 篇疑似重复，编辑已确认继续", f"{n} possible duplicate(s); an editor chose to continue")
    style = s.get("style") or {}
    if style.get("status") != "disabled" and not style.get("examples"):
        flag("没有用上风格样例，重点看语气和格式", "No house-style example was used; check tone and format")
    elif style.get("examples") and float(style.get("confidence") or 0) < LOW_STYLE_CONFIDENCE:
        c = float(style["confidence"])
        flag(f"风格样例不够像（置信度 {c:.2f}）", f"House-style examples are a weak match (confidence {c:.2f})")
    if checks["dropped_numbers"]:
        n = len(checks["dropped_numbers"])
        flag(f"原文有 {n} 个数字没写进稿子，确认是不是该删", f"{n} figure(s) from the source were left out; confirm that is intended")
    if not checks["fact_anchor_count"]:
        flag("模型没有列出事实锚点，逐条核对事实", "The model listed no fact anchors; check facts one by one")
    tail_zh = f"；要重点看 {len(attention)} 处" if attention else ""
    tail_en = f"; {len(attention)} item(s) for the reviewer" if attention else ""
    events.emit(s["run_id"], "validate", "done", "数字核对通过：稿子里没有原文以外的数字" + tail_zh,
                {"checks": checks, "attention": attention},
                en=f"Figure check passed: all {checks['numbers_in_draft']} figures in the draft appear in the source" + tail_en)
    return {"checks": checks, "attention": attention, "attention_en": attention_en}


def human_review(s: EditorialState) -> dict:
    """人工节点：编辑通过或退回。interrupt 之前不做任何写操作（恢复时这个节点会从头再跑一遍）。"""
    prompt = {"type": "review", "question": "审核这篇稿子", "draft_id": s.get("draft_id", ""),
              "attention": s.get("attention", []), "checks": s.get("checks", {})}
    draft_id = s["draft_id"]
    # Each conflict suspends at a new interrupt. On resume LangGraph replays previous
    # answers in order. A stale revision can never match again, even after an undo.
    while True:
        answer = interrupt(prompt) or {}
        decision = answer.get("decision")
        if decision == "approve" and "version" in answer and answer["version"] != "model":
            prompt = {**prompt, "question": "请重新核对当前显示的草稿，再决定是否签发。"}
            continue
        if decision not in ("approve", "reject"):
            raise StepFailed("审核只能选「通过」或「退回」", en="Review accepts only approve or reject")
        draft = app_state.draft_store.get(draft_id)
        if not draft:
            raise StepFailed("草稿不存在", en="Draft not found")
        score = answer.get("score")
        note = (answer.get("note") or "").strip()
        revision = answer.get("expected_revision")
        try:
            check_revision(draft, revision)
            if decision == "approve" and draft.get("status") not in ("approved", "published"):
                reviewed = app_state.draft_store.approve(draft_id, score=score, note=note, expected_revision=revision)
            elif decision == "reject" and draft.get("status") != "rejected":
                reviewed = app_state.draft_store.reject(draft_id, reason=note, score=score, expected_revision=revision)
            else:
                reviewed = draft  # 服务重启前已保存相同的决定。
                break
        except RevisionConflict as e:
            prompt = {**prompt, "question": str(e), "revision_conflict": True}
            continue
        except ValueError as e:
            raise StepFailed(str(e), en="Could not record the review decision") from e
        app_state.edit_log.record_review(reviewed, decision, score, note)
        break
    by = answer.get("by", "")
    review = {"decision": decision, "by": by, "note": note, "score": score,
              "revision": int(reviewed.get("edit_count") or 0)}
    verb_en = "approved" if decision == "approve" else "rejected"
    events.emit(s["run_id"], "human_review", "decision",
                ("审核通过" if decision == "approve" else "退回") + (f"：{note}" if note else ""), review,
                en=f"{by or 'Reviewer'} {verb_en}" + (f": {note}" if note else ""))
    out: dict[str, Any] = {"review": review}
    if decision == "reject":
        out["outcome"] = "rejected"
    elif not (s.get("options") or {}).get("publish_platform"):
        out["outcome"] = "approved"
    return out


def publish(s: EditorialState) -> dict:
    """发布：走 /publish 的同一段代码（审核关卡 + 同一稿同一平台只发一次），重试不会发两遍。"""
    from ..routers.publish import publish_to_platform
    from ..schemas.publish import PublishReq

    opts = s.get("options") or {}
    platform = opts.get("publish_platform")
    draft = app_state.draft_store.get(s["draft_id"])
    if not draft:
        raise StepFailed("草稿不存在", en="Draft not found")
    # 同一份快照先验版再组装发布内容。旧检查点没有版本，只能确认未经编辑的初稿。
    review = s.get("review") or {}
    if review.get("decision") != "approve" or review.get("revision", 0) != int(draft.get("edit_count") or 0):
        raise StepFailed("稿件版本已变，不能按旧审批发布。请停止流程，重新送审。",
                         en="The draft changed after sign-off. Stop this run and submit the new version for review.")
    req = PublishReq(platform=platform, mode=opts.get("publish_mode") or "",
                     version={"title": draft.get("title", ""), "body": draft.get("content", "")},
                     draft_id=s["draft_id"])
    events.emit(s["run_id"], "publish", "attempt", f"发布到 {platform}", en=f"Publishing to {platform}")
    with faults.active(s["run_id"]):
        if faults.take("publish_fail"):
            events.emit(s["run_id"], "publish", "retry", "平台暂时不可用（注入的故障）",
                        en="Transient failure: platform temporarily unavailable (injected fault)")
            raise TransientError("平台暂时不可用", en="platform temporarily unavailable")
    try:
        res = publish_to_platform(req)
    except HTTPException as e:
        en = f"Publishing failed (HTTP {e.status_code})"
        events.emit(s["run_id"], "publish", "error", str(e.detail), en=en)
        raise StepFailed(str(e.detail), en=en) from e
    res = dict(res)
    where = str(res.get("url") or res.get("remote_id"))
    if res.get("duplicate"):
        events.emit(s["run_id"], "publish", "done", "之前已经发过，没有重复发：" + where, res,
                    en="Already published before; not sent again: " + where)
    else:
        events.emit(s["run_id"], "publish", "done", "已发布：" + where, res, en="Published: " + where)
    return {"publish": res, "outcome": "published"}


# ------------------------------------------------------------------ 路由
def after_duplicates(s: EditorialState) -> str:
    return "duplicate_gate" if s.get("duplicates") else "retrieve_style"


def after_duplicate_gate(s: EditorialState) -> str:
    return END if s.get("duplicate_decision") == "stop" else "retrieve_style"


def after_review(s: EditorialState) -> str:
    if (s.get("review") or {}).get("decision") != "approve":
        return END
    return "publish" if (s.get("options") or {}).get("publish_platform") else END


def build_graph(checkpointer):
    g = StateGraph(EditorialState)
    g.add_node("load_article", load_article)
    g.add_node("check_duplicates", check_duplicates)
    g.add_node("duplicate_gate", duplicate_gate)
    g.add_node("retrieve_style", retrieve_style)
    g.add_node("generate", generate, retry_policy=retry_policy())
    g.add_node("validate", validate)
    g.add_node("human_review", human_review)
    g.add_node("publish", publish, retry_policy=retry_policy())
    g.add_edge(START, "load_article")
    g.add_edge("load_article", "check_duplicates")
    g.add_conditional_edges("check_duplicates", after_duplicates, ["duplicate_gate", "retrieve_style"])
    g.add_conditional_edges("duplicate_gate", after_duplicate_gate, ["retrieve_style", END])
    g.add_edge("retrieve_style", "generate")
    g.add_edge("generate", "validate")
    g.add_edge("validate", "human_review")
    g.add_conditional_edges("human_review", after_review, ["publish", END])
    g.add_edge("publish", END)
    return g.compile(checkpointer=checkpointer)


NODE_LABELS = {
    "load_article": "读文章", "check_duplicates": "查重", "duplicate_gate": "重复确认（人）",
    "retrieve_style": "找风格样例", "generate": "改写", "validate": "核对",
    "human_review": "人工审核", "publish": "发布",
}
NODE_LABELS_EN = {
    "load_article": "Load article", "check_duplicates": "Dedup", "duplicate_gate": "Duplicate check (human)",
    "retrieve_style": "House-style examples", "generate": "Rewrite", "validate": "Checks",
    "human_review": "Human review", "publish": "Publish",
}
