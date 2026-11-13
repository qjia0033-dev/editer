"""编辑部工作流接口的请求 / 响应模型。"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from .common import JSONDict, OpenOut, Out


class WorkflowStartReq(BaseModel):
    article_id: str
    output_language: Literal["en", "zh"] = "en"            # 稿子写成什么语言；BMI 是英文媒体，默认英文
    humanize: Literal["auto", "always", "never"] = "auto"   # 去 AI 腔：auto = AI 腔分数达到阈值才做
    publish_platform: Literal["website"] | None = None   # 审核通过后自动发到 WordPress；不填就只走到审核通过
    publish_mode: Literal["draft", "publish"] | None = None
    style_library: str | None = None
    instruction: str | None = Field(default=None, max_length=2000)
    faults: JSONDict | None = None   # 故障注入，只在 WORKFLOW_FAULTS=on 时生效，见 app/faults.py


class WorkflowDecisionReq(BaseModel):
    decision: Literal["continue", "stop", "approve", "reject"]
    note: str = Field(default="", max_length=2000)
    score: int | None = Field(default=None, ge=1, le=5)
    version: Literal["model", "humanized"] | None = None   # 通过时用哪一版；不填：有去 AI 腔版就用它


class WorkflowRunOut(OpenOut):
    """一次运行。state / events / pending 的内容来自各节点，形状随节点变化，所以开放透传。"""
    run_id: str
    article_id: str
    status: str
    current_node: str = ""
    current_label: str = ""
    error: str = ""
    error_en: str = ""
    current_label_en: str = ""
    draft_id: str = ""
    options: JSONDict = {}
    pending: Any = None
    state: JSONDict | None = None
    events: list[JSONDict] | None = None
    metrics: JSONDict | None = None


class WorkflowRunListOut(Out):
    runs: list[WorkflowRunOut]


class WorkflowStatsOut(OpenOut):
    """工作台顶部概览。by_status 的键随状态变化，开放透传。"""
    runs: int
    waiting: int
    needs_attention: int
    avg_seconds_to_review: float | None = None
    first_pass_rate: float | None = None
    auto_retries: int
    cost_usd: float
    tokens: int


class WorkflowGraphOut(Out):
    mermaid: str
    nodes: dict[str, str]
    nodes_en: dict[str, str]
    faults_enabled: bool   # WORKFLOW_FAULTS=on：工作台显示「演示故障」选项
