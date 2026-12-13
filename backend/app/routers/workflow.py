"""编辑部工作流接口：开始一次运行、看进度、人工拍板、重试、停止。"""
from __future__ import annotations

from fastapi import HTTPException, Request

from .. import auth, faults
from ..agents import editorial_graph as eg, runs
from ..schemas.workflow import (WorkflowDecisionReq, WorkflowGraphOut, WorkflowRunListOut, WorkflowRunOut,
                                WorkflowStartReq, WorkflowStatsOut)
from .base import ContractRouter

router = ContractRouter(tags=["workflow"])


def _call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except runs.RunError as e:
        raise HTTPException(status_code=e.status_code, detail=e.message)


@router.get("/workflow/graph", response_model=WorkflowGraphOut)
def workflow_graph():
    return {"mermaid": runs.mermaid(), "nodes": eg.NODE_LABELS, "nodes_en": eg.NODE_LABELS_EN,
            "faults_enabled": faults.enabled()}


@router.get("/workflow/stats", response_model=WorkflowStatsOut)
def workflow_stats():
    return runs.stats()


@router.get("/workflow/runs", response_model=WorkflowRunListOut)
def list_workflow_runs(limit: int = 50):
    return {"runs": runs.list_runs(limit)}


@router.get("/workflow/queue", response_model=WorkflowRunListOut)
def workflow_queue():
    return {"runs": runs.desk_queue()}


@router.post("/workflow/runs", response_model=WorkflowRunOut)
def start_workflow_run(req: WorkflowStartReq, request: Request):
    user = auth.current_user(request)
    # 不把省略的属性序列化为 null：省略表示继承，显式 null 表示本篇清空。
    overrides = req.model_dump(include={"style_library", "instruction"}, exclude_unset=True)
    return _call(runs.start, req.article_id, user=user.username, output_language=req.output_language,
                 publish_platform=req.publish_platform,
                 publish_mode=req.publish_mode, use_style=req.use_style, fault_spec=req.faults, **overrides)


@router.get("/workflow/runs/{run_id}", response_model=WorkflowRunOut)
def get_workflow_run(run_id: str):
    return _call(runs.get, run_id)


@router.post("/workflow/runs/{run_id}/decision", response_model=WorkflowRunOut)
def decide_workflow_run(run_id: str, req: WorkflowDecisionReq, request: Request):
    user = auth.current_user(request)
    if req.decision in ("approve", "reject"):
        auth.require_role(user, "reviewer")  # 审核要审稿人；重复确认编辑就能做
    return _call(runs.decide, run_id, req.decision, user=user.username, note=req.note, score=req.score,
                 expected_revision=req.expected_revision)


@router.post("/workflow/runs/{run_id}/retry", response_model=WorkflowRunOut)
def retry_workflow_run(run_id: str, request: Request):
    return _call(runs.retry, run_id, user=auth.current_user(request).username)


@router.post("/workflow/runs/{run_id}/stop", response_model=WorkflowRunOut)
def stop_workflow_run(run_id: str, request: Request):
    return _call(runs.stop, run_id, user=auth.current_user(request).username)
