"""Lint API router —— 启动 Lint、查询任务状态.

参照架构文档 §10.1.4 Lint API + §4.3 时序图.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from llm_wiki.fs import WikiFS, WikiNotFoundError
from llm_wiki.llm import LLMGateway
from llm_wiki.llm_client import LLMClient
from llm_wiki.memory_index import IndexService
from llm_wiki.pending_service import PendingService
from llm_wiki.schema_loader import SchemaLoader
from llm_wiki.workflow.engine import WorkflowEngine
from llm_wiki.workflow.lint import LintWorkflow

router = APIRouter(prefix="/api/wikis", tags=["lint"])

# ---------------------------------------------------------------------------
# Shared service injection (set by main.py at startup)
# ---------------------------------------------------------------------------

_shared_index_service: IndexService | None = None
_shared_wiki_fs: WikiFS | None = None


def set_index_service(index_service: IndexService) -> None:
    """Inject shared IndexService instance."""
    global _shared_index_service
    _shared_index_service = index_service


def set_wiki_fs(wiki_fs: WikiFS) -> None:
    """Inject shared WikiFS instance."""
    global _shared_wiki_fs
    _shared_wiki_fs = wiki_fs


# ---------------------------------------------------------------------------
# Pydantic models
# ---------------------------------------------------------------------------


class StartLintResponse(BaseModel):
    job_id: str = Field(..., description="任务 ID")
    status: str = Field(..., description="任务状态: planning | drafting | pending_review | committing | done | failed")
    wiki_id: str = Field(..., description="Wiki ID")
    message: str = Field(..., description="状态说明")


class JobStatusResponse(BaseModel):
    job_id: str = Field(..., description="任务 ID")
    status: str = Field(..., description="任务状态")
    workflow_type: str = Field(..., description="工作流类型: lint")
    wiki_id: str = Field(..., description="Wiki ID")
    current_step: int = Field(..., description="当前步骤索引")
    total_steps: int = Field(..., description="总步骤数")
    progress: dict = Field(default_factory=dict, description="进度信息")
    error: Optional[str] = Field(None, description="错误信息")
    created_at: Optional[str] = Field(None, description="创建时间")
    updated_at: Optional[str] = Field(None, description="更新时间")


class LintReportResponse(BaseModel):
    report_id: str = Field(..., description="报告 ID")
    wiki_id: str = Field(..., description="Wiki ID")
    status: str = Field(..., description="报告状态: completed | partial | failed")
    issue_count: int = Field(..., description="发现问题总数")
    pending_count: int = Field(..., description="生成修复建议数")
    issues: list[dict] = Field(default_factory=list, description="问题列表")
    pending_ids: list[str] = Field(default_factory=list, description="待确认修复 ID 列表")
    data_gaps: list[dict] = Field(default_factory=list, description="数据缺口建议列表")
    missing_concepts: list[dict] = Field(default_factory=list, description="重要概念缺页面列表")
    created_at: Optional[str] = Field(None, description="报告创建时间")


# ---------------------------------------------------------------------------
# Dependency injection helpers
# ---------------------------------------------------------------------------


def _get_data_dir() -> str:
    return os.environ.get("LLM_WIKI_DATA_DIR", str(Path(__file__).resolve().parents[3] / "data"))


def _get_wiki_fs() -> WikiFS:
    if _shared_wiki_fs is not None:
        return _shared_wiki_fs
    return WikiFS(_get_data_dir())


def _get_engine() -> WorkflowEngine:
    return WorkflowEngine(_get_data_dir())


def _get_memory_index() -> IndexService:
    if _shared_index_service is not None:
        return _shared_index_service
    return IndexService()


def _get_schema_loader() -> SchemaLoader:
    return SchemaLoader()


def _get_pending_service() -> PendingService:
    wiki_fs = _get_wiki_fs()
    index_service = _get_memory_index()
    return PendingService(wiki_fs=wiki_fs, index_service=index_service)


def _get_llm_client() -> LLMClient:
    from llm_wiki.config import ConfigManager
    from llm_wiki.cost_service import CostService

    data_dir = Path(_get_data_dir())
    config = ConfigManager(data_dir).load()
    cost_service = CostService(data_dir)

    gateway = LLMGateway(
        api_key=config.anthropic_api_key or "",
        default_model=config.anthropic_default_model,
        base_url=config.anthropic_base_url,
    )
    return LLMClient(
        gateway=gateway,
        cost_service=cost_service,
        budget_model=getattr(config, "anthropic_budget_model", None) or "claude-haiku-4-5",
    )


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


@router.post("/{wiki_id}/lint", response_model=StartLintResponse, status_code=202)
async def start_lint(wiki_id: str) -> StartLintResponse:
    """启动 Lint 工作流.

    触发 Scan → Analyze → Propose Fix → Report 四阶段流程。
    返回 job_id 用于轮询状态。

    Raises:
        HTTPException 404: Wiki 不存在.
        HTTPException 409: 该 wiki 已有进行中的 Lint 任务.
    """
    wiki_fs = _get_wiki_fs()

    # 验证 wiki 存在
    try:
        wiki_fs.get_wiki(wiki_id)
    except WikiNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    engine = _get_engine()

    # 检查是否有进行中的 lint 任务
    in_progress = engine.list_jobs(wiki_id=wiki_id, status="planning")
    in_progress += engine.list_jobs(wiki_id=wiki_id, status="drafting")
    in_progress += engine.list_jobs(wiki_id=wiki_id, status="pending_review")
    in_progress += engine.list_jobs(wiki_id=wiki_id, status="committing")

    if in_progress:
        latest = in_progress[0]
        return StartLintResponse(
            job_id=latest.id,
            status=latest.status,
            wiki_id=wiki_id,
            message="该 wiki 已有进行中的 Lint 任务",
        )

    # 启动 Lint 工作流
    llm_client = _get_llm_client()
    memory_index = _get_memory_index()
    schema_loader = _get_schema_loader()
    pending_service = _get_pending_service()

    lint_workflow = LintWorkflow(
        llm_client=llm_client,
        memory_index=memory_index,
        schema_loader=schema_loader,
        pending_service=pending_service,
        wiki_fs=wiki_fs,
        batch_size=50,
    )

    try:
        result = await lint_workflow.run(wiki_id=wiki_id, engine=engine)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Lint 启动失败: {exc}") from exc

    return StartLintResponse(
        job_id=result.job_id,
        status=result.status,
        wiki_id=wiki_id,
        message="Lint 任务已启动" if result.status != "failed" else f"Lint 任务失败: {result.error}",
    )


@router.get("/{wiki_id}/lint/jobs/{job_id}", response_model=JobStatusResponse)
async def get_lint_job_status(wiki_id: str, job_id: str) -> JobStatusResponse:
    """查询 Lint 任务状态.

    复用工作流引擎的 job checkpoint 查询能力。

    Raises:
        HTTPException 404: Job 不存在.
    """
    engine = _get_engine()
    checkpoint = engine.get_job_status(job_id)

    if not checkpoint:
        raise HTTPException(status_code=404, detail=f"Job not found: {job_id}")

    if checkpoint.wiki_id != wiki_id:
        raise HTTPException(status_code=404, detail=f"Job {job_id} 不属于 wiki {wiki_id}")

    # 计算进度
    progress = {}
    if checkpoint.step_results:
        last_step = checkpoint.step_results[-1]
        progress = {
            "current_step": checkpoint.current_step,
            "total_steps": checkpoint.total_steps,
            "last_step_name": last_step.get("name", ""),
            "last_step_status": last_step.get("status", ""),
        }

    return JobStatusResponse(
        job_id=checkpoint.id,
        status=checkpoint.status,
        workflow_type=checkpoint.type,
        wiki_id=checkpoint.wiki_id,
        current_step=checkpoint.current_step,
        total_steps=checkpoint.total_steps,
        progress=progress,
        error=checkpoint.step_results[-1].get("error") if checkpoint.step_results and checkpoint.status == "failed" else None,
        created_at=checkpoint.created_at.isoformat() if checkpoint.created_at else None,
        updated_at=checkpoint.updated_at.isoformat() if checkpoint.updated_at else None,
    )


@router.get("/{wiki_id}/lint/report", response_model=LintReportResponse)
async def get_lint_report(wiki_id: str) -> LintReportResponse:
    """获取最新的 Lint 健康报告.

    从 .wiki-meta/lint-report.yaml 读取。

    Raises:
        HTTPException 404: Wiki 不存在或报告不存在.
    """
    wiki_fs = _get_wiki_fs()

    try:
        paths = wiki_fs.get_wiki(wiki_id)
    except WikiNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    report_path = paths.base_path / ".wiki-meta" / "lint-report.yaml"
    if not report_path.exists():
        raise HTTPException(status_code=404, detail="Lint 报告不存在，请先运行 Lint")

    try:
        import yaml
        data = yaml.safe_load(report_path.read_text(encoding="utf-8")) or {}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"读取 Lint 报告失败: {exc}") from exc

    return LintReportResponse(
        report_id=data.get("report_id", ""),
        wiki_id=data.get("wiki_id", wiki_id),
        status=data.get("status", "unknown"),
        issue_count=data.get("issue_count", 0),
        pending_count=data.get("pending_count", 0),
        issues=data.get("issues", []),
        pending_ids=data.get("pending_ids", []),
        data_gaps=data.get("data_gaps", []),
        missing_concepts=data.get("missing_concepts", []),
        created_at=data.get("created_at"),
    )
