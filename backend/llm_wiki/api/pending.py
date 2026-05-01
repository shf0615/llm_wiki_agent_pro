"""Pending API router —— 待确认变更的查询、审批、拒绝、编辑、批量审批.

参照架构文档 §10.1.4 接口契约.
"""

from __future__ import annotations
from pathlib import Path

import os
from typing import Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from llm_wiki.fs import WikiFS
from llm_wiki.memory_index import IndexService
from llm_wiki.pending_service import (
    BatchRollbackError,
    DiffApplyError,
    PendingNotFoundError,
    PendingService,
)

router = APIRouter(prefix="/api/wikis", tags=["pending"])


# ---------------------------------------------------------------------------
# Pydantic models
# ---------------------------------------------------------------------------


class PendingItemResponse(BaseModel):
    id: str = Field(..., description="Pending 变更 ID")
    operation_type: str = Field(..., description="操作类型: create | update | delete")
    target_path: str = Field(..., description="目标页面路径")
    diff_content: str = Field(..., description="统一 diff 文本")
    reason: str = Field(..., description="变更原因")
    source_ref: Optional[str] = Field(None, description="关联 source ID")
    status: str = Field(..., description="状态: pending | approved | rejected | edited")
    created_at: Optional[str] = Field(None, description="创建时间 ISO")


class PendingListResponse(BaseModel):
    items: list[PendingItemResponse] = Field(..., description="Pending 列表")


class ApproveResponse(BaseModel):
    id: str = Field(..., description="Pending ID")
    status: str = Field(..., description="committed")
    applied_at: str = Field(..., description="应用时间 ISO")


class RejectResponse(BaseModel):
    id: str = Field(..., description="Pending ID")
    status: str = Field(..., description="rejected")


class EditApproveRequest(BaseModel):
    diff_content: str = Field(..., description="用户编辑后的统一 diff 文本")


class BatchApproveRequest(BaseModel):
    pending_ids: list[str] = Field(..., description="要批量审批的 Pending ID 列表")


class BatchApproveResponse(BaseModel):
    approved: list[str] = Field(default_factory=list, description="成功审批的 ID 列表")
    failed: list[dict] = Field(default_factory=list, description="失败的 ID 及错误信息")
    rolled_back: list[str] = Field(
        default_factory=list, description="回滚的 ID 列表"
    )


# ---------------------------------------------------------------------------
# Dependency injection helper
# ---------------------------------------------------------------------------


def get_pending_service() -> PendingService:
    """获取 PendingService 实例."""
    data_dir = os.environ.get(
        "LLM_WIKI_DATA_DIR", str(Path(__file__).resolve().parents[3] / "data")
    )
    wiki_fs = WikiFS(data_dir)
    index_service = IndexService()
    return PendingService(wiki_fs, index_service)


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


@router.get("/{wiki_id}/pending", response_model=PendingListResponse)
async def list_pending(
    wiki_id: str,
    status: Optional[str] = Query(
        "pending", description="状态过滤: pending | approved | rejected | all"
    ),
    limit: int = Query(50, ge=1, le=200, description="返回数量限制"),
) -> PendingListResponse:
    """获取待确认变更列表.

    从 `.wiki-meta/pending/*.yaml` 文件读取，按文件名排序（内含时间戳前缀）。
    """
    service = get_pending_service()
    try:
        items = service.list_pending(wiki_id=wiki_id, status=status, limit=limit)
        return PendingListResponse(
            items=[PendingItemResponse(**item) for item in items]
        )
    except PendingNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post(
    "/{wiki_id}/pending/{pending_id}/approve", response_model=ApproveResponse
)
async def approve_pending(wiki_id: str, pending_id: str) -> ApproveResponse:
    """审批单个待确认变更.

    流程：
    1. 读取 `.wiki-meta/pending/{id}.yaml`
    2. 应用 diff 到文件系统
    3. 更新内存索引
    4. 更新 index.md + log.md（通过 hook）
    5. 移动 YAML 到 `.wiki-meta/pending/archived/`
    """
    service = get_pending_service()
    try:
        result = service.approve(wiki_id, pending_id)
        return ApproveResponse(**result)
    except PendingNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except DiffApplyError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post(
    "/{wiki_id}/pending/{pending_id}/reject", response_model=RejectResponse
)
async def reject_pending(wiki_id: str, pending_id: str) -> RejectResponse:
    """拒绝待确认变更.

    将 YAML 移动到 `.wiki-meta/pending/archived/`，状态设为 rejected。
    """
    service = get_pending_service()
    try:
        result = service.reject(wiki_id, pending_id)
        return RejectResponse(**result)
    except PendingNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post(
    "/{wiki_id}/pending/{pending_id}/edit", response_model=ApproveResponse
)
async def edit_and_approve_pending(
    wiki_id: str,
    pending_id: str,
    request: EditApproveRequest,
) -> ApproveResponse:
    """编辑后确认.

    使用用户提供的 diff_content 替换原 diff，然后执行 approve 流程。
    """
    service = get_pending_service()
    try:
        result = service.edit_and_approve(wiki_id, pending_id, request.diff_content)
        return ApproveResponse(**result)
    except PendingNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except DiffApplyError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post(
    "/{wiki_id}/pending/batch-approve", response_model=BatchApproveResponse
)
async def batch_approve_pending(
    wiki_id: str,
    request: BatchApproveRequest,
) -> BatchApproveResponse:
    """批量审批待确认变更.

    按 pending_ids 顺序逐个执行 approve：
    - 每个 approve 前备份目标文件到 `.wiki-meta/pending/.batch-backup/{timestamp}/{target_path}`
    - 任一 step 失败时，立即停止后续执行
    - 回滚：将已执行变更的文件从备份恢复，从内存索引中撤销对应更新
    - 清理备份目录
    - 失败的 pending 保持 pending 状态

    如果回滚过程中再次发生错误，返回 500 BatchRollbackError，需人工介入检查 `.batch-backup/`。
    """
    service = get_pending_service()
    try:
        result = service.batch_approve(wiki_id, request.pending_ids)
        return BatchApproveResponse(**result)
    except PendingNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except BatchRollbackError as exc:
        raise HTTPException(status_code=500, detail=str(exc))
    except DiffApplyError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
