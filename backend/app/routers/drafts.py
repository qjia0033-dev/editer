"""草稿：列表、编辑、审核、提交、导出。"""
from __future__ import annotations
from fastapi import HTTPException
from fastapi.responses import FileResponse
from pathlib import Path

from .. import state
from ..agents.runs import pending_review_for, review_ownership_lock
from ..draft_store import RevisionConflict
from ..schemas.drafts import DraftApproveReq, DraftRejectReq, DraftReviewReq, DraftUpdateReq
from ..services.drafts import _get_draft_or_404, _publish_draft_export, with_current_check
from ..schemas.drafts import DraftListOut, DraftOut, ExportsOut
from .base import ContractRouter

router = ContractRouter(tags=["drafts"])


@router.get("/drafts", response_model=DraftListOut)
def drafts():
    stats = state.draft_store.stats()
    items = state.draft_store.list()
    return {"drafts": items, **stats}


@router.get("/drafts/{draft_id}", response_model=DraftOut)
def draft_detail(draft_id: str):
    return with_current_check(_get_draft_or_404(draft_id))


@router.patch("/drafts/{draft_id}", response_model=DraftOut)
def update_draft(draft_id: str, req: DraftUpdateReq):
    """编辑草稿。改前改后的全文会记进修订日志——这是将来训练唯一的对齐信号。"""
    before = state.draft_store.get(draft_id)      # 必须在 update 之前读，否则拿不到旧稿
    if not before:
        raise HTTPException(status_code=404, detail="草稿不存在")
    try:
        updated = state.draft_store.update(draft_id, req.title, req.content,
                                           expected_revision=req.expected_revision)
    except KeyError:
        raise HTTPException(status_code=404, detail="草稿不存在")
    except RevisionConflict as e:
        raise HTTPException(status_code=409, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    state.edit_log.record_edit(before, before.get("title", ""), before.get("content", ""),
                         updated.get("title", ""), updated.get("content", ""))
    return with_current_check(updated)


def _require_standalone(draft_id: str) -> None:
    draft = _get_draft_or_404(draft_id)
    if pending_review_for(draft):
        raise HTTPException(status_code=409, detail="此稿正在工作流中等待处理，请回到审稿台确认。")


@router.post("/drafts/{draft_id}/approve", response_model=DraftOut)
def approve_draft(draft_id: str, req: DraftApproveReq | None = None):
    req = req or DraftApproveReq()
    try:
        with review_ownership_lock:
            _require_standalone(draft_id)
            reviewed = state.draft_store.approve(
                draft_id, score=req.score, note=req.note, expected_revision=req.expected_revision,
            )
    except KeyError:
        raise HTTPException(status_code=404, detail="草稿不存在")
    except RevisionConflict as e:
        raise HTTPException(status_code=409, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    state.edit_log.record_review(reviewed, "approve", req.score, req.note)
    return reviewed


@router.post("/drafts/{draft_id}/reject", response_model=DraftOut)
def reject_draft(draft_id: str, req: DraftRejectReq | None = None):
    """驳回草稿：记录驳回原因与审核备注，进入修订历史。"""
    req = req or DraftRejectReq()
    try:
        with review_ownership_lock:
            _require_standalone(draft_id)
            reviewed = state.draft_store.reject(
                draft_id, reason=req.reason, score=req.score, expected_revision=req.expected_revision,
            )
    except KeyError:
        raise HTTPException(status_code=404, detail="草稿不存在")
    except RevisionConflict as e:
        raise HTTPException(status_code=409, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    state.edit_log.record_review(reviewed, "reject", req.score, req.reason)
    return reviewed


@router.post("/drafts/{draft_id}/review", response_model=DraftOut)
def review_draft(draft_id: str, req: DraftReviewReq):
    """只记录审核评分/备注，不改变草稿状态。"""
    try:
        return state.draft_store.review(draft_id, score=req.score, note=req.note or "")
    except KeyError:
        raise HTTPException(status_code=404, detail="草稿不存在")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/drafts/{draft_id}/submit", response_model=DraftOut)
def submit_draft(draft_id: str):
    """送审：把草稿箱里的稿子推进审核队列。"""
    _get_draft_or_404(draft_id)
    try:
        return state.draft_store.submit(draft_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/drafts/{draft_id}/publish", response_model=DraftOut)
def publish_draft(draft_id: str):
    draft = _get_draft_or_404(draft_id)
    # 先查状态再导出：没通过审核的稿子不能在 exports/ 里留下文件
    if draft.get("status") != "approved":
        raise HTTPException(status_code=400, detail="只有审核通过的草稿才能发布")
    try:
        result = _publish_draft_export(draft)
        return state.draft_store.publish(draft_id, result)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/exports", response_model=ExportsOut)
def exports():
    """列出已经发布导出的文件。"""
    if not state.EXPORT_DIR.exists():
        return {"count": 0, "files": []}
    files = []
    paths = list(state.EXPORT_DIR.glob("published-*.*"))
    for path in sorted(paths, reverse=True):
        if path.suffix.lower() not in {".csv", ".json"}:
            continue
        files.append({
            "name": path.name,
            "url": f"/exports/{path.name}",
            "size": path.stat().st_size,
        })
    return {"count": len(files), "files": files}


@router.get("/exports/{filename}")
def download_export(filename: str):
    """下载发布导出的 CSV/JSON 文件。"""
    if Path(filename).name != filename:
        raise HTTPException(status_code=404, detail="文件不存在")
    path = state.EXPORT_DIR / filename
    if not path.exists() or path.suffix.lower() not in {".csv", ".json"}:
        raise HTTPException(status_code=404, detail="文件不存在")
    return FileResponse(path, filename=filename)
