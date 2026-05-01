"""WikiMgmt API router —— Wiki CRUD、回收站、健康检查.

参照架构文档 §10.1.1 接口契约.
"""

from __future__ import annotations

import io
import os
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from llm_wiki.wiki_service import (
    InvalidWikiNameError,
    WikiNameExistsError,
    WikiNotFoundServiceError,
    WikiService,
)

router = APIRouter(prefix="/api/wikis", tags=["wikis"])


# ---------------------------------------------------------------------------
# Pydantic models for request/response
# ---------------------------------------------------------------------------


class CreateWikiRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=50, description="Wiki 名称")
    template: str = Field(default="default", description="初始模板: default | research | empty")


class WikiResponse(BaseModel):
    id: str = Field(..., description="Wiki UUID")
    name: str = Field(..., description="Wiki 名称")
    slug: str = Field(..., description="URL-safe 标识符")
    base_path: str = Field(..., description="文件系统路径")
    page_count: int = Field(..., description="页面数量")
    source_count: int = Field(..., description="Source 数量")
    last_activity: Optional[str] = Field(None, description="最后活动时间 (ISO 8601)")
    created_at: str = Field(..., description="创建时间 (ISO 8601)")


class TrashEntryResponse(BaseModel):
    trash_name: str = Field(..., description="回收站中的目录名")
    original_slug: str = Field(..., description="原始 slug")
    deleted_at: str = Field(..., description="删除时间")
    wiki: Optional[dict] = Field(None, description="原始 wiki 信息（如果可解析）")


class HealthResponse(BaseModel):
    status: str = Field(..., description="系统状态: ok | degraded | error")
    wiki_count: int = Field(..., description="活跃 wiki 数量")
    index_ready: bool = Field(..., description="内存索引是否就绪")
    version: str = Field(..., description="系统版本")
    disk_free_gb: float = Field(..., description="剩余磁盘空间 (GB)")


# ---------------------------------------------------------------------------
# Dependency injection helper
# ---------------------------------------------------------------------------


def get_wiki_service() -> WikiService:
    """获取 WikiService 实例.

    生产环境应替换为适当的依赖注入，确保共享同一实例.
    """
    data_dir = os.environ.get("LLM_WIKI_DATA_DIR", str(Path(__file__).resolve().parents[3] / "data"))
    return WikiService(data_dir)


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


@router.post("", response_model=WikiResponse, status_code=201)
async def create_wiki(request: CreateWikiRequest) -> WikiResponse:
    """创建新 Wiki.

    初始化目录结构（schema.md、index.md、log.md、pages/、sources/、
    attachments/、.wiki-meta/），支持 default/research/empty 模板.

    Raises:
        HTTPException 400: 名称格式非法.
        HTTPException 409: 名称已存在.
    """
    service = get_wiki_service()

    try:
        info = service.create_wiki(name=request.name, template=request.template)
    except InvalidWikiNameError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except WikiNameExistsError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    return WikiResponse(
        id=info.id,
        name=info.name,
        slug=info.slug,
        base_path=info.base_path,
        page_count=info.page_count,
        source_count=info.source_count,
        last_activity=info.last_activity.isoformat() if info.last_activity else None,
        created_at=info.created_at.isoformat(),
    )


@router.get("", response_model=list[WikiResponse])
async def list_wikis() -> list[WikiResponse]:
    """列出所有 Wiki（含实时统计）.

    page_count 和 source_count 从内存索引或文件系统实时统计，
    last_activity 从 log.md 最后一条记录获取.
    """
    service = get_wiki_service()
    wikis = service.list_wikis()

    return [
        WikiResponse(
            id=w.id,
            name=w.name,
            slug=w.slug,
            base_path=w.base_path,
            page_count=w.page_count,
            source_count=w.source_count,
            last_activity=w.last_activity.isoformat() if w.last_activity else None,
            created_at=w.created_at.isoformat(),
        )
        for w in wikis
    ]


@router.delete("/{wiki_id}")
async def delete_wiki(wiki_id: str) -> dict:
    """删除 Wiki（移入 trash/，保留 30 天）.

    Raises:
        HTTPException 404: Wiki 不存在.
    """
    service = get_wiki_service()

    try:
        trash_path = service.delete_wiki(wiki_id)
    except WikiNotFoundServiceError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    return {
        "status": "deleted",
        "wiki_id": wiki_id,
        "trash_path": str(trash_path),
        "retention_days": 30,
    }


@router.post("/{wiki_id}/recover", response_model=WikiResponse)
async def recover_wiki(wiki_id: str) -> WikiResponse:
    """从 trash/ 恢复 Wiki.

    wiki_id 参数实际为 trash 中的目录名（如 'ai-research-20260430-120000'）.

    Raises:
        HTTPException 404: Trash 条目不存在.
    """
    service = get_wiki_service()

    try:
        info = service.recover_wiki(wiki_id)
    except WikiNotFoundServiceError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    return WikiResponse(
        id=info.id,
        name=info.name,
        slug=info.slug,
        base_path=info.base_path,
        page_count=info.page_count,
        source_count=info.source_count,
        last_activity=info.last_activity.isoformat() if info.last_activity else None,
        created_at=info.created_at.isoformat(),
    )


@router.get("/trash", response_model=list[TrashEntryResponse])
async def list_trash() -> list[TrashEntryResponse]:
    """列出回收站中的所有 Wiki."""
    service = get_wiki_service()
    entries = service.list_trash()

    result: list[TrashEntryResponse] = []
    for e in entries:
        wiki_dict = None
        if e.get("wiki") is not None:
            w = e["wiki"]
            wiki_dict = {
                "id": w.id,
                "name": w.name,
                "slug": w.slug,
                "base_path": w.base_path,
                "page_count": w.page_count,
                "source_count": w.source_count,
                "last_activity": w.last_activity.isoformat() if w.last_activity else None,
                "created_at": w.created_at.isoformat(),
            }
        result.append(
            TrashEntryResponse(
                trash_name=e["trash_name"],
                original_slug=e["original_slug"],
                deleted_at=e["deleted_at"],
                wiki=wiki_dict,
            )
        )
    return result


@router.delete("/trash/{trash_name}")
async def permanently_delete_trash(trash_name: str) -> dict:
    """永久删除回收站中的 Wiki.

    Raises:
        HTTPException 404: Trash 条目不存在.
    """
    service = get_wiki_service()

    try:
        service.permanently_delete_trash(trash_name)
    except WikiNotFoundServiceError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    return {
        "status": "permanently_deleted",
        "trash_name": trash_name,
    }


@router.get("/health", response_model=HealthResponse)
async def health_check() -> HealthResponse:
    """系统健康检查.

    返回系统状态、wiki 数量、索引就绪状态、版本、磁盘空间.
    """
    service = get_wiki_service()
    health = service.health_check()

    return HealthResponse(
        status=health["status"],
        wiki_count=health["wiki_count"],
        index_ready=health["index_ready"],
        version=health["version"],
        disk_free_gb=health["disk_free_gb"],
    )


@router.get("/{wiki_id}", response_model=WikiResponse)
async def get_wiki(wiki_id: str) -> WikiResponse:
    """获取单个 Wiki 信息.

    Raises:
        HTTPException 404: Wiki 不存在.
    """
    service = get_wiki_service()
    try:
        info = service.get_wiki(wiki_id)
    except WikiNotFoundServiceError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    return WikiResponse(
        id=info.id,
        name=info.name,
        slug=info.slug,
        base_path=info.base_path,
        page_count=info.page_count,
        source_count=info.source_count,
        last_activity=info.last_activity.isoformat() if info.last_activity else None,
        created_at=info.created_at.isoformat(),
    )


@router.get("/{wiki_id}/export")
async def export_wiki(wiki_id: str) -> StreamingResponse:
    """导出 Wiki 为 ZIP 文件.

    将整个 wiki 目录（含 pages、sources、attachments、.wiki-meta）打包为 ZIP.

    Raises:
        HTTPException 404: Wiki 不存在.
    """
    service = get_wiki_service()

    try:
        info = service.get_wiki(wiki_id)
    except WikiNotFoundServiceError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    wiki_path = Path(info.base_path)
    buf = io.BytesIO()

    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for file_path in wiki_path.rglob("*"):
            if file_path.is_file():
                arcname = file_path.relative_to(wiki_path).as_posix()
                zf.write(file_path, arcname)

    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{wiki_id}.zip"'},
    )
