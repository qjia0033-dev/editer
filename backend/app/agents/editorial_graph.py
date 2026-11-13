"""BMI 编辑部工作流：LangGraph 状态图。

    START → 读文章 → 查重 ─┬─(疑似重复)→ 重复确认（人）─┬─(继续)→ 找风格样例
                         └──────────(没有重复)─────────┘            │
                                                                    ↓
          END ←(退回)─ 人工审核 ←─┬─ AI 腔检测 ←── 核对 ←── 改写（临时故障自动重试）
                         ↑     └(分数高)→ 去 AI 腔（人话改写）─┐
                         └──────────────────────────────────┘
                         │(通过)
                         ↓
                 要发布？──是──→ 发布到 WordPress（防重复）→ END
                         └─否─→ END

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
    ai_tone: dict            # 自研检测：分数、风险档、命中的句子、阈值、要不要去 AI 腔
    humanized: dict          # 去 AI 腔的结果：另一版正文、前后分数；ok=False 时是没成功的原因
    review: dict             # decision / by / note / score / version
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
    from ..services.style import _resolve_style
    opts = s.get("options") or {}
    article = app_state.store.get_article(s["article_id"]) or {}
    with faults.active(s["run_id"]):
        if faults.peek("empty_retrieval"):
            ctx = {"examples": [], "status": "empty", "confidence": 0.0, "profile": {},
                   "diagnostics": {"injected": True}}
        else:
            ctx = _resolve_style(_source_text(article), True, int(opts.get("style_top_k") or 3),
                                 opts.get("style_library"), float(opts.get("style_min_score") or 0.18))
    examples = [{"article_id": e.get("article_id", ""), "title": e.get("title", ""), "url": e.get("url", ""),
                 "score": e.get("score")} for e in ctx.get("examples") or []]
    style = {"status": ctx.get("status", ""), "confidence": float(ctx.get("confidence") or 0.0),
             "examples": examples, "best_score": (ctx.get("diagnostics") or {}).get("best_score")}
    if examples:
        events.emit(s["run_id"], "retrieve_style", "done",
                    f"找到 {len(examples)} 篇风格样例，置信度 {style['confidence']:.2f}", style,
                    en=f"Found {len(examples)} house-style example(s), confidence {style['confidence']:.2f}")
    else:
        events.emit(s["run_id"], "retrieve_style", "flag",
                    f"没有找到够像的风格样例（{style['status']}），照常改写，审核时重点看风格", style,
                    en=f"No close house-style example ({style['status']}); rewriting anyway, reviewer should check tone")
    return {"style_ctx": ctx, "style": style}


def _existing_draft(article_id: str) -> dict | None:
    drafts = [d for d in app_state.draft_store.list() if d.get("article_id") == article_id]
    return drafts[0] if drafts else None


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
            events.emit(run_id, "generate", "done", "这篇文章已经有草稿，直接接着用", {"draft_id": existing["id"]},
                        en="A draft already exists for this article; reusing it")
            return {"draft_id": existing["id"]}
        raise StepFailed("这篇文章已经改写过，但找不到对应草稿", en="Article was rewritten before but its draft is missing")
    opts = s.get("options") or {}
    lang = opts.get("output_language") or "en"
    instruction = opts.get("instruction") or (
        "Rewrite this as an English business news article for small and medium business owners in Malaysia. "
        "Keep every fact, figure, name and quote from the source; add nothing that is not in the source."
        if lang == "en" else "写成一篇中文商业新闻稿，保留事实，不新增原文没有的信息。")
    req = RewriteReq(article_id=article_id, use_style=True, instruction=instruction,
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
    if not style.get("examples"):
        flag("没有用上风格样例，重点看语气和格式", "No house-style example was used; check tone and format")
    elif float(style.get("confidence") or 0) < LOW_STYLE_CONFIDENCE:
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


def humanize_threshold() -> int:
    """AI 腔分数到这个值就自动去 AI 腔。默认 32：自研检测英文的中风险线
    （2026-08 标定：模型写的英文平均 36.9 分，人写的最高 45；阈值 32 上 AI 命中 80%、人写误报 5%）。"""
    try:
        return int(os.getenv("WORKFLOW_HUMANIZE_AT", "32"))
    except ValueError:
        return 32


def _tone_summary(scan: dict) -> dict:
    hits = [{"rule": h.get("rule"), "label": h.get("rule_label"), "label_en": h.get("rule_label_en"),
             "severity": h.get("severity"), "quote": (h.get("quote") or "")[:220]} for h in (scan.get("hits") or [])[:4]]
    return {"score": scan.get("ai_pattern_score", 0), "risk": scan.get("risk_level", ""),
            "naturalness": scan.get("naturalness_pct"), "rule_hits": scan.get("rule_hits") or {}, "top_hits": hits}


def detect_ai_tone(s: EditorialState) -> dict:
    """AI 腔检测：用自研规则引擎给稿子打分（本地规则，不调模型、不花钱）。分数决定要不要去 AI 腔。"""
    from .. import self_detector
    draft = app_state.draft_store.get(s["draft_id"]) or {}
    lang = (s.get("options") or {}).get("output_language") or "en"
    tone = _tone_summary(self_detector.scan(draft.get("content", ""), lang))
    mode = (s.get("options") or {}).get("humanize") or "auto"
    cut = humanize_threshold()
    tone["threshold"] = cut
    tone["mode"] = mode
    go = mode == "always" or (mode == "auto" and tone["score"] >= cut)
    tone["will_humanize"] = go
    if go:
        why_zh = "设置为总是去 AI 腔" if mode == "always" else f"达到 {cut} 分"
        why_en = "set to always humanize" if mode == "always" else f"at or above {cut}"
        events.emit(s["run_id"], "detect_ai_tone", "flag", f"AI 腔 {tone['score']} 分（{tone['risk']}），{why_zh}，下一步去 AI 腔",
                    tone, en=f"AI-tone score {tone['score']} ({tone['risk']}), {why_en}; humanizing next")
    else:
        why_zh = "设置为不去 AI 腔" if mode == "never" else f"低于 {cut} 分"
        why_en = "humanize turned off" if mode == "never" else f"below {cut}"
        events.emit(s["run_id"], "detect_ai_tone", "done", f"AI 腔 {tone['score']} 分（{tone['risk']}），{why_zh}，跳过去 AI 腔",
                    tone, en=f"AI-tone score {tone['score']} ({tone['risk']}), {why_en}; skipping humanize")
    out: dict[str, Any] = {"ai_tone": tone}
    if not go and tone["score"] >= cut:   # 分数高但设置成不去 AI 腔：提醒审稿人
        out["attention"] = list(s.get("attention") or []) + [f"AI 腔 {tone['score']} 分，偏模板化，重点看开头和结尾"]
        out["attention_en"] = list(s.get("attention_en") or []) + [
            f"AI-tone score {tone['score']}: reads templated; check the opening and ending"]
    return out


def _add_attention(s: EditorialState, zh: str, en: str) -> dict:
    return {"attention": list(s.get("attention") or []) + [zh], "attention_en": list(s.get("attention_en") or []) + [en]}


def humanize(s: EditorialState) -> dict:
    """去 AI 腔：调用人话改写管线（往返翻译打散 → 轻度顺句 → 按检测命中逐句改），生成另一版给审稿人选。

    这是锦上添花的一步：临时故障照常自动重试；其他失败不卡流程，保留原稿进审核，并在审核时提示。
    出来的稿子再拿原文（含发布日期）做一次数字核对，多出原文没有的数字就整版丢掉。
    """
    from .. import fact_check, self_detector
    from ..schemas.texttools import HumanizeReq
    from ..services.humanize import _perform_humanize
    from ..services.rewrite_parse import published_date_words

    run_id = s["run_id"]
    opts = s.get("options") or {}
    lang = opts.get("output_language") or "en"
    draft = app_state.draft_store.get(s["draft_id"]) or {}
    text = draft.get("content", "")
    events.emit(run_id, "humanize", "attempt", "调用人话改写去 AI 腔", en="Running the humanize pipeline")
    req = HumanizeReq(text=text, lang=lang, mode="full", translate_direction="roundtrip", keep_terms=True,
                      polish=True, use_style=bool(opts.get("style_library")), style_library=opts.get("style_library"))
    try:
        with faults.active(run_id):
            out = _perform_humanize(req)
    except ServiceError as e:
        if isinstance(e.__cause__, _TRANSIENT_LLM):
            what = _LLM_EN.get(type(e.__cause__), "temporary model failure")
            events.emit(run_id, "humanize", "retry", f"临时故障：{e}", en=f"Transient failure: {what}")
            raise TransientError(str(e), en=what) from e
        events.emit(run_id, "humanize", "flag", f"去 AI 腔没成功，保留原稿进审核：{e}",
                    en="Humanize did not succeed; the model draft goes to review unchanged")
        return {"humanized": {"ok": False, "reason": str(e)[:300]},
                **_add_attention(s, "去 AI 腔没成功，只有模型初稿一版", "Humanize failed; only the model draft is available")}
    new_text = str(out.get("rewritten_text") or "").strip()
    article = app_state.store.get_article(s["article_id"]) or {}
    reference = _source_text(article) + "\n" + published_date_words(article.get("published_at"))
    invented = fact_check.compare(reference, new_text)["new"]
    if invented:
        events.emit(run_id, "humanize", "flag", "去 AI 腔版本出现了原文没有的数字，整版丢掉：" + "、".join(invented[:5]),
                    en="The humanized version introduced figures not in the source; discarded")
        return {"humanized": {"ok": False, "reason": "invented figures: " + ", ".join(invented[:5])},
                **_add_attention(s, "去 AI 腔那版多出了原文没有的数字，已丢掉", "The humanized version added figures and was discarded")}
    after = _tone_summary(self_detector.scan(new_text, lang))
    before = (s.get("ai_tone") or {}).get("score")
    hz = {"ok": True, "text": new_text, "score_before": before, "score_after": after["score"],
          "risk_after": after["risk"], "top_hits_after": after["top_hits"],
          "steps": [st.get("name") for st in out.get("steps") or []],
          "words_before": len(text.split()), "words_after": len(new_text.split())}
    events.emit(run_id, "humanize", "done", f"去 AI 腔完成：AI 腔 {before} → {after['score']} 分，审核时二选一",
                {"score_before": before, "score_after": after["score"]},
                en=f"Humanized: AI-tone score {before} → {after['score']}; reviewer picks a version")
    return {"humanized": hz, **_add_attention(
        s, f"有两版可选：去 AI 腔版 {after['score']} 分，模型初稿 {before} 分",
        f"Two versions: humanized (AI-tone {after['score']}) and model draft (AI-tone {before}); pick one")}


def human_review(s: EditorialState) -> dict:
    """人工节点：编辑通过或退回。interrupt 之前不做任何写操作（恢复时这个节点会从头再跑一遍）。"""
    hz = s.get("humanized") or {}
    answer = interrupt({"type": "review", "question": "审核这篇稿子", "draft_id": s.get("draft_id", ""),
                        "attention": s.get("attention", []), "checks": s.get("checks", {}),
                        "versions": ["model", "humanized"] if hz.get("ok") else ["model"]})
    answer = answer or {}
    decision = answer.get("decision")
    if decision not in ("approve", "reject"):
        raise StepFailed("审核只能选「通过」或「退回」", en="Review accepts only approve or reject")
    draft_id = s["draft_id"]
    draft = app_state.draft_store.get(draft_id)
    if not draft:
        raise StepFailed("草稿不存在", en="Draft not found")
    score = answer.get("score")
    note = (answer.get("note") or "").strip()
    # 去 AI 腔做过的话，审稿人二选一；选了去 AI 腔那版，先把草稿正文换掉（草稿库会记一次编辑历史）再通过
    version = answer.get("version") or ("humanized" if hz.get("ok") else "model")
    if version == "humanized" and not hz.get("ok"):
        raise StepFailed("这篇没有可用的去 AI 腔版本", en="There is no humanized version for this draft")
    from ..services.drafts import _log_review
    try:
        if decision == "approve" and version == "humanized" and draft.get("content") != hz.get("text"):
            app_state.draft_store.update(draft_id, content=hz["text"])
            draft = app_state.draft_store.get(draft_id) or draft
        if decision == "approve" and draft.get("status") not in ("approved", "published"):
            _log_review(draft_id, "approve", score, note)
            app_state.draft_store.approve(draft_id, score=score, note=note)
        elif decision == "reject" and draft.get("status") != "rejected":
            _log_review(draft_id, "reject", score, note)
            app_state.draft_store.reject(draft_id, reason=note, score=score)
    except ValueError as e:
        raise StepFailed(str(e), en="Could not record the review decision") from e
    by = answer.get("by", "")
    review = {"decision": decision, "by": by, "note": note, "score": score, "version": version}
    verb_en = "approved" if decision == "approve" else "rejected"
    which_zh = "（用去 AI 腔版）" if decision == "approve" and version == "humanized" else ""
    which_en = " the humanized version" if decision == "approve" and version == "humanized" else ""
    events.emit(s["run_id"], "human_review", "decision",
                ("审核通过" if decision == "approve" else "退回") + which_zh + (f"：{note}" if note else ""), review,
                en=f"{by or 'Reviewer'} {verb_en}{which_en}" + (f": {note}" if note else ""))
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
    draft = app_state.draft_store.get(s["draft_id"]) or {}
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


def after_tone(s: EditorialState) -> str:
    return "humanize" if (s.get("ai_tone") or {}).get("will_humanize") else "human_review"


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
    g.add_node("detect_ai_tone", detect_ai_tone)
    g.add_node("humanize", humanize, retry_policy=retry_policy())
    g.add_node("human_review", human_review)
    g.add_node("publish", publish, retry_policy=retry_policy())
    g.add_edge(START, "load_article")
    g.add_edge("load_article", "check_duplicates")
    g.add_conditional_edges("check_duplicates", after_duplicates, ["duplicate_gate", "retrieve_style"])
    g.add_conditional_edges("duplicate_gate", after_duplicate_gate, ["retrieve_style", END])
    g.add_edge("retrieve_style", "generate")
    g.add_edge("generate", "validate")
    g.add_edge("validate", "detect_ai_tone")
    g.add_conditional_edges("detect_ai_tone", after_tone, ["humanize", "human_review"])
    g.add_edge("humanize", "human_review")
    g.add_conditional_edges("human_review", after_review, ["publish", END])
    g.add_edge("publish", END)
    return g.compile(checkpointer=checkpointer)


NODE_LABELS = {
    "load_article": "读文章", "check_duplicates": "查重", "duplicate_gate": "重复确认（人）",
    "retrieve_style": "找风格样例", "generate": "改写", "validate": "核对",
    "human_review": "人工审核", "publish": "发布", "detect_ai_tone": "AI 腔检测", "humanize": "去 AI 腔",
}
NODE_LABELS_EN = {
    "load_article": "Load article", "check_duplicates": "Dedup", "duplicate_gate": "Duplicate check (human)",
    "retrieve_style": "House-style examples", "generate": "Rewrite", "validate": "Checks",
    "human_review": "Human review", "publish": "Publish", "detect_ai_tone": "AI-tone check", "humanize": "Humanize",
}
