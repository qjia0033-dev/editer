"""平台规则和文案矩阵保存。"""
from __future__ import annotations
import re
import time
from fastapi import HTTPException

from .. import platforms as platforms_mod, self_detector as detect_engine, state
from ..config import settings
from ..fetch import _chunk
from ..models import Article, stable_id
from ..schemas.matrix import MatrixSaveReq, PlatformCheckReq
from ..services.matrix import _matrix_short_name
from ..textutil import _short_text
from ..schemas.matrix import MatrixSaveOut, PlatformCheckOut, PlatformsOut
from .base import ContractRouter

router = ContractRouter(tags=["matrix"])


@router.get("/platforms", response_model=PlatformsOut)
def platforms_list():
    return {"platforms": platforms_mod.public_specs()}


@router.post("/platforms/check", response_model=PlatformCheckOut)
def platforms_check(req: PlatformCheckReq):
    if req.platform not in platforms_mod.PLATFORMS:
        raise HTTPException(status_code=400, detail=f"未知平台：{req.platform}")
    return platforms_mod.check(req.platform, req.title, req.body, req.hashtags, req.digest,
                               req.bullets, req.seo_title, req.seo_description)


@router.post("/matrix/save", response_model=MatrixSaveOut)
def matrix_save(req: MatrixSaveReq):
    """每个版本存一份草稿；素材只入池一次。路径同 /humanize/save。"""
    source = (req.source_text or "").strip()
    if not source:
        raise HTTPException(status_code=400, detail="素材原文不能为空")
    if not req.versions:
        raise HTTPException(status_code=400, detail="没有可保存的版本")
    for v in req.versions:
        if v.platform not in platforms_mod.PLATFORMS:
            raise HTTPException(status_code=400, detail=f"未知平台：{v.platform}")
        if not (v.body or "").strip():
            raise HTTPException(status_code=400, detail=f"{platforms_mod.PLATFORMS[v.platform]['name']}的正文为空")
    src_title = (req.source_title or "").strip() or _short_text(source, 40)
    art = Article(
        id=stable_id("", f"matrix:{src_title}:{time.time_ns()}"),
        title=src_title, url="", source="文案矩阵",
        published_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        summary=_short_text(source, 300), full_text=source,
        chunks=_chunk(source, 800, 100),
    )
    state.store.add_candidates([art])
    state.store.save_article(art.id)
    article = art.to_dict()

    ids = []
    for v in req.versions:
        spec = platforms_mod.PLATFORMS[v.platform]
        body = v.body.strip()
        tags = platforms_mod._clean_tags(v.hashtags, spec["tags_style"])
        bullets = platforms_mod._clean_bullets(v.bullets)
        title = (v.title or "").strip()
        label = title if title else _short_text(body, 30)
        draft_title = f"[{_matrix_short_name(v.platform)}] {label}"
        content = body
        if bullets:
            content += "\n\n" + "\n".join("• " + b for b in bullets)
        if tags and spec["hashtags"]:
            content += "\n\n" + " ".join(tags)
        scan = detect_engine.scan(body, spec["lang_default"])
        draft = state.draft_store.create(
            article, content, settings.rewrite_model, f"文案矩阵：{spec['name']}", [],
            submitted=bool(req.submit),
            automation={
                "prompt_version": "matrix-v1",
                "structured": {"suggested_title": draft_title, "platform": v.platform,
                               "digest": v.digest or "", "hashtags": tags,
                               "bullets": bullets, "seo_title": v.seo_title or "",
                               "seo_description": v.seo_description or "",
                               "category": spec["category"]},
                "quality": {
                    "style_confidence": 0.0, "style_status": "disabled",
                    "estimated_char_count": len(re.sub(r"\s", "", content)),
                    "estimated_word_count": len(content.split()),
                    "self_detect_score": scan["ai_pattern_score"],
                    "self_detect_risk": scan["risk_level"],
                    "self_detect_hits": scan["rule_hits"],
                    "fact_map_present": False, "self_check_present": False,
                    "fact_guardrail_present": False, "fact_check_present": False,
                },
            },
        )
        ids.append(draft["id"])
    return {"article_id": article.get("id", ""), "drafts": ids, "submitted": bool(req.submit)}
