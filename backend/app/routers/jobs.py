"""后台任务接口：提交、列表、查询。"""
from __future__ import annotations
from fastapi import HTTPException

from .. import state
from ..api_errors import ServiceError
from ..jobs import _public_job
from ..schemas.articles import IngestReq
from ..schemas.matrix import MatrixReq
from ..schemas.rewrite import BatchRewriteReq, ComposeReq, RewriteReq
from ..schemas.texttools import HumanizeReq
from ..services.ingest import _resolve_ingest_sources
from ..services.matrix import _validate_matrix_req
from ..textutil import _short_text
from ..schemas.jobs import JobListOut, JobOut
from .base import ContractRouter

router = ContractRouter(tags=["jobs"])


@router.post("/jobs/matrix", response_model=JobOut)
def jobs_matrix(req: MatrixReq):
    try:
        _validate_matrix_req(req)
    except ServiceError as e:
        raise HTTPException(status_code=e.status_code, detail=str(e))
    return _public_job(state.job_manager.submit(
        "matrix", req.model_dump(), title=f"文案矩阵：{len(req.platforms)} 个平台"))


@router.post("/jobs/ingest", response_model=JobOut)
def jobs_ingest(req: IngestReq | None = None):
    keys = req.resolved_keys() if req else []
    try:
        selected_sources = _resolve_ingest_sources(keys)
    except ServiceError as e:
        raise HTTPException(status_code=e.status_code, detail=str(e))
    if not keys:
        title = "采集：全部来源"
    elif len(keys) == 1:
        title = f"采集：{selected_sources[0].get('name') or keys[0]}"
    else:
        title = f"采集：{len(selected_sources)} 个来源"
    return state.job_manager.submit("ingest", {"sources": keys}, title=title)


@router.post("/jobs/rewrite", response_model=JobOut)
def jobs_rewrite(req: RewriteReq):
    return state.job_manager.submit("rewrite", req.model_dump(), title="重写草稿")


@router.post("/jobs/rewrite/batch", response_model=JobOut)
def jobs_rewrite_batch(req: BatchRewriteReq):
    if not req.article_ids:
        raise HTTPException(status_code=400, detail="请选择要重写的文章")
    title = f"批量重写 {len(req.article_ids)} 篇"
    return state.job_manager.submit("rewrite_batch", req.model_dump(), title=title)


@router.post("/jobs/humanize", response_model=JobOut)
def jobs_humanize(req: HumanizeReq):
    """人话改写的后台任务版：管线要串 4-5 次模型调用，前端默认走这个。"""
    return _public_job(state.job_manager.submit("humanize", req.model_dump(), title="人话处理"))


@router.post("/jobs/compose", response_model=JobOut)
def jobs_compose(req: ComposeReq):
    topic = (req.topic or "").strip()
    if not topic:
        raise HTTPException(status_code=400, detail="请填写写作主题")
    return state.job_manager.submit("compose", req.model_dump(),
                              title=f"AI 写作：{_short_text(topic, 20)}")


@router.get("/jobs", response_model=JobListOut)
def jobs_list(limit: int = 50):
    return {"jobs": [_public_job(job) for job in state.job_manager.list(limit)]}


@router.get("/jobs/{job_id}", response_model=JobOut)
def jobs_get(job_id: str):
    job = state.job_manager.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="任务不存在")
    return _public_job(job)
