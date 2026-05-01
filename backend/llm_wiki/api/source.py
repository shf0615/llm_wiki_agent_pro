"""Source API router —— Source 上传、列表、删除、影响报告.

参照架构文档 §10.1.2 接口契约.
"""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field

from llm_wiki.source_service import (
    DiskSpaceError,
    FileTooLargeError,
    SourceNotFoundError,
    SourceService,
    UnsupportedTypeError,
)
from llm_wiki.fs import WikiNotFoundError

router = APIRouter(prefix="/api", tags=["sources"])


# ---------------------------------------------------------------------------
# Pydantic models for request/response
# ---------------------------------------------------------------------------


class SourceResponse(BaseModel):
    id: str = Field(..., description="Source UUID")
    filename: str = Field(..., description="原始文件名")
    file_path: str = Field(..., description="相对 wiki 根目录的文件路径")
    size: int = Field(..., description="文件大小（字节）")
    content_type: str = Field(..., description="MIME 类型")
    extract_status: str = Field(..., description="文本提取状态: pending | extracting | done | failed")
    ingest_status: str = Field(..., description="Ingest 状态: pending | ingesting | done | failed")
    page_count: Optional[int] = Field(None, description="PDF 页数（如适用）")
    created_at: str = Field(..., description="创建时间 (ISO 8601)")


class UploadSourceResponse(BaseModel):
    id: str = Field(..., description="Source UUID")
    filename: str = Field(..., description="原始文件名")
    status: str = Field(..., description="上传状态: uploaded")
    size: int = Field(..., description="文件大小（字节）")
    content_type: str = Field(..., description="MIME 类型")
    created_at: str = Field(..., description="创建时间 (ISO 8601)")


class ImpactReportResponse(BaseModel):
    source_id: str = Field(..., description="Source UUID")
    pages_to_delete: list[str] = Field(..., description="建议删除的页面（仅依赖此 source）")
    pages_to_update: list[str] = Field(..., description="建议修订的页面（还依赖其他 source）")
    orphaned_pages: list[str] = Field(..., description="删除后可能变为孤立的页面")
    total_affected: int = Field(..., description="受影响的页面总数")


class DeleteSourceResponse(BaseModel):
    status: str = Field(..., description="删除状态: deleted")
    source_id: str = Field(..., description="Source UUID")
    filename: str = Field(..., description="原始文件名")


# ---------------------------------------------------------------------------
# Dependency injection helper
# ---------------------------------------------------------------------------


def get_source_service() -> SourceService:
    """获取 SourceService 实例.

    生产环境应替换为适当的依赖注入，确保共享同一实例.
    """
    data_dir = os.environ.get("LLM_WIKI_DATA_DIR", str(Path(__file__).resolve().parents[3] / "data"))
    return SourceService(data_dir)


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


@router.post("/wikis/{wiki_id}/sources", response_model=UploadSourceResponse, status_code=201)
async def upload_source(
    wiki_id: str,
    file: UploadFile = File(..., description="要上传的文件"),
) -> UploadSourceResponse:
    """上传 Source 文件到指定 Wiki.

    支持 pdf, md, txt, png, jpg（最大 50MB）.
    文件保存为 sources/{source-id}-{原始文件名}.

    Raises:
        HTTPException 400: 请求格式错误.
        HTTPException 404: Wiki 不存在.
        HTTPException 413: 文件超过 50MB.
        HTTPException 415: 不支持的文件类型.
        HTTPException 507: 磁盘空间不足.
    """
    service = get_source_service()

    # 读取文件内容
    try:
        content = await file.read()
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"无法读取文件: {exc}") from exc

    # 确定 content_type
    content_type = file.content_type
    if content_type is None:
        content_type = "application/octet-stream"

    try:
        record = service.upload_source(
            wiki_id=wiki_id,
            filename=file.filename or "unnamed",
            content=content,
            content_type=content_type,
        )
    except WikiNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except FileTooLargeError as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    except UnsupportedTypeError as exc:
        raise HTTPException(status_code=415, detail=str(exc)) from exc
    except DiskSpaceError as exc:
        raise HTTPException(status_code=507, detail=str(exc)) from exc

    return UploadSourceResponse(
        id=record.id,
        filename=record.filename,
        status="uploaded",
        size=record.file_size,
        content_type=record.content_type,
        created_at=record.created_at,
    )


@router.get("/wikis/{wiki_id}/sources", response_model=list[SourceResponse])
async def list_sources(wiki_id: str) -> list[SourceResponse]:
    """列出 Wiki 中的所有 Source.

    从 .wiki-meta/source-registry.yaml 读取，该文件在 source 上传时自动维护.

    Raises:
        HTTPException 404: Wiki 不存在.
    """
    service = get_source_service()

    try:
        records = service.list_sources(wiki_id)
    except WikiNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    return [
        SourceResponse(
            id=r.id,
            filename=r.filename,
            file_path=r.file_path,
            size=r.file_size,
            content_type=r.content_type,
            extract_status=r.extract_status,
            ingest_status=r.ingest_status,
            page_count=r.page_count,
            created_at=r.created_at,
        )
        for r in records
    ]


@router.get("/wikis/{wiki_id}/sources/{source_id}/impact", response_model=ImpactReportResponse)
async def get_impact_report(wiki_id: str, source_id: str) -> ImpactReportResponse:
    """获取 Source 删除的影响报告预检.

    分析 source_refs 关联的页面（扫描所有 pages/*.md 的 frontmatter），
    生成影响报告：哪些页面将删除/保留/需修订.

    Raises:
        HTTPException 404: Wiki 或 Source 不存在.
    """
    service = get_source_service()

    try:
        report = service.get_impact_report(wiki_id, source_id)
    except WikiNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except SourceNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    return ImpactReportResponse(
        source_id=report.source_id,
        pages_to_delete=report.pages_to_delete,
        pages_to_update=report.pages_to_update,
        orphaned_pages=report.orphaned_pages,
        total_affected=len(report.pages_to_delete) + len(report.pages_to_update),
    )


@router.delete("/wikis/{wiki_id}/sources/{source_id}")
async def delete_source(
    wiki_id: str,
    source_id: str,
    confirm: bool = Query(default=False, description="确认执行删除（前端应先展示影响报告）"),
) -> DeleteSourceResponse:
    """删除 Source.

    先通过 GET /impact 获取影响报告，用户确认后调用此接口执行级联删除.
    实际删除操作：
    1. 删除 sources/ 中的文件
    2. 删除 .wiki-meta/extracted/ 中的提取文本缓存
    3. 从 source-registry.yaml 中移除记录

    Raises:
        HTTPException 404: Wiki 或 Source 不存在.
    """
    service = get_source_service()

    try:
        result = service.delete_source(wiki_id, source_id)
    except WikiNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except SourceNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    return DeleteSourceResponse(
        status=result["status"],
        source_id=result["source_id"],
        filename=result["filename"],
    )
