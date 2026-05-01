"""Ingest API router —— 启动 Ingest、查询任务状态.

参照架构文档 §10.1.3 接口契约.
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
from llm_wiki.page_service import PageService
from llm_wiki.pending_service import PendingService
from llm_wiki.schema_loader import SchemaLoader
from llm_wiki.text_extractor import TextExtractor
from llm_wiki.workflow.engine import WorkflowEngine
from llm_wiki.workflow.ingest import (
    AlreadyIngestingError,
    IngestWorkflow,
    SourceNotFoundError,
)

router = APIRouter(prefix="/api", tags=["ingest"])


# ---------------------------------------------------------------------------
# Pydantic models
# ---------------------------------------------------------------------------


class StartIngestRequest(BaseModel):
    source_ids: list[str] = Field(
        ...,
        min_length=1,
        description="要 Ingest 的 source ID 列表（支持批量）",
    )


class StartIngestResponse(BaseModel):
    job_id: str = Field(..., description="任务 ID")
    status: str = Field(..., description="任务状态: planning | drafting | pending_review | committing | done | failed")
    source_count: int = Field(..., description="Source 数量")
    estimated_pages: int = Field(..., description="预估影响页面数（Plan 阶段后更新）")


class JobStatusResponse(BaseModel):
    job_id: str = Field(..., description="任务 ID")
    status: str = Field(..., description="任务状态")
    progress: dict = Field(..., description="进度信息 {current, total}")
    pending_changes: list[dict] = Field(default_factory=list, description="待确认变更列表")
    error: Optional[str] = Field(None, description="错误信息（如有）")


class PendingChangePreview(BaseModel):
    id: str = Field(..., description="Pending ID")
    target_path: str = Field(..., description="目标页面路径")
    operation_type: str = Field(..., description="操作类型: create | update | delete")
    preview: str = Field(..., description="变更原因/预览")


# ---------------------------------------------------------------------------
# Dependency injection helpers
# ---------------------------------------------------------------------------


def _get_data_dir() -> str:
    return os.environ.get("LLM_WIKI_DATA_DIR", str(Path(__file__).resolve().parents[3] / "data"))


def _get_wiki_fs() -> WikiFS:
    return WikiFS(Path(_get_data_dir()))


def _get_engine() -> WorkflowEngine:
    return WorkflowEngine(Path(_get_data_dir()))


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


def _get_text_extractor() -> TextExtractor:
    return TextExtractor()


def _get_schema_loader() -> SchemaLoader:
    return SchemaLoader()


# 共享 IndexService 缓存（与 api.page 保持一致，启动时从文件系统重建）
_index_services: dict[str, IndexService] = {}


def _get_shared_index_service() -> IndexService:
    """获取共享的 IndexService 实例（按数据目录缓存）."""
    data_dir = _get_data_dir()
    if data_dir not in _index_services:
        index_service = IndexService()
        wiki_fs = WikiFS(Path(data_dir))
        for wiki in wiki_fs.list_wikis():
            index_service.build_from_wiki(wiki.base_path, wiki.slug)
        _index_services[data_dir] = index_service
    return _index_services[data_dir]


def _get_page_service() -> PageService:
    wiki_fs = _get_wiki_fs()
    index_service = _get_shared_index_service()
    return PageService(wiki_fs, index_service)


def _get_pending_service() -> PendingService:
    wiki_fs = _get_wiki_fs()
    index_service = _get_shared_index_service()
    return PendingService(wiki_fs, index_service)


def _get_ingest_workflow() -> IngestWorkflow:
    return IngestWorkflow(
        llm_client=_get_llm_client(),
        text_extractor=_get_text_extractor(),
        schema_loader=_get_schema_loader(),
        page_service=_get_page_service(),
        pending_service=_get_pending_service(),
        wiki_fs=_get_wiki_fs(),
    )


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


@router.post("/wikis/{wiki_id}/ingest", response_model=StartIngestResponse, status_code=202)
async def start_ingest(wiki_id: str, request: StartIngestRequest) -> StartIngestResponse:
    """启动 Ingest 工作流.

    输入 source_ids 列表，系统依次执行：
    1. Extract: 提取 source 文本
    2. Plan: LLM 分析 affected pages
    3. Draft: LLM 生成每个页面的内容
    4. CommitPending: 创建待确认记录

    Raises:
        HTTPException 404: Wiki 或 Source 不存在.
        HTTPException 409: 该 wiki 已有进行中的 Ingest.
    """
    workflow = _get_ingest_workflow()
    engine = _get_engine()

    try:
        result = await workflow.run(
            wiki_id=wiki_id,
            source_ids=request.source_ids,
            engine=engine,
            background=True,
        )
    except SourceNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except AlreadyIngestingError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    # 计算预估页面数
    estimated_pages = 0
    for sr in result.step_results:
        if sr.get("name") == "plan" and sr.get("status") == "done":
            affected = sr.get("result", {}).get("affected_pages", [])
            estimated_pages = len(affected)
            break

    return StartIngestResponse(
        job_id=result.job_id,
        status=result.status,
        source_count=len(request.source_ids),
        estimated_pages=estimated_pages,
    )


@router.get("/wikis/{wiki_id}/ingest/jobs/{job_id}", response_model=JobStatusResponse)
async def get_job_status(wiki_id: str, job_id: str) -> JobStatusResponse:
    """查询 Ingest 任务状态.

    Returns:
        任务状态、进度、待确认变更预览.

    Raises:
        HTTPException 404: Job 不存在.
    """
    workflow = _get_ingest_workflow()
    engine = _get_engine()

    status = await workflow.get_job_status(engine, job_id)
    if not status:
        raise HTTPException(status_code=404, detail=f"Job not found: {job_id}")

    return JobStatusResponse(
        job_id=status["job_id"],
        status=status["status"],
        progress=status["progress"],
        pending_changes=status.get("pending_changes", []),
        error=status.get("error"),
    )
