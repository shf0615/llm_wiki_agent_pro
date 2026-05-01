"""Page API router —— 页面浏览、编辑、锁定、搜索.

参照架构文档 §10.1.6 接口契约.
"""

from __future__ import annotations
from pathlib import Path

import os
from typing import Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from llm_wiki.fs import WikiFS
from llm_wiki.memory_index import IndexService
from llm_wiki.page_service import (
    ConcurrentEditError,
    PageLockedError,
    PageNotFoundError,
    PageService,
)

router = APIRouter(prefix="/api/wikis", tags=["pages"])


# ---------------------------------------------------------------------------
# Pydantic models
# ---------------------------------------------------------------------------


class PageListResponse(BaseModel):
    total: int = Field(..., description="总页面数")
    page: int = Field(..., description="当前页码")
    page_size: int = Field(..., description="每页数量")
    items: list[dict] = Field(..., description="页面列表")


class PageDetailResponse(BaseModel):
    id: str = Field(..., description="页面 UUID")
    relative_path: str = Field(..., description="相对 pages/ 的路径")
    title: str = Field(..., description="页面标题")
    content: str = Field(..., description="完整 markdown 内容")
    page_type: str = Field(..., description="页面类型")
    status: str = Field(..., description="状态: normal | protected | locked")
    source_refs: list[str] = Field(default_factory=list, description="来源引用")
    outgoing_links: list[str] = Field(default_factory=list, description="出链")
    incoming_links: list[str] = Field(default_factory=list, description="入链")
    word_count: int = Field(..., description="字数")
    frontmatter: dict = Field(default_factory=dict, description="YAML frontmatter")
    created_at: Optional[str] = Field(None, description="创建时间 ISO")
    updated_at: Optional[str] = Field(None, description="更新时间 ISO")


class PageSaveRequest(BaseModel):
    content: str = Field(..., description="完整 markdown 内容")
    frontmatter: Optional[dict] = Field(None, description="可选 frontmatter 更新")
    expected_mtime: Optional[float] = Field(
        None,
        description="客户端读取时的文件 mtime，用于并发编辑检测",
    )


class PageSaveResponse(BaseModel):
    id: str = Field(..., description="页面 UUID")
    relative_path: str = Field(..., description="页面路径")
    updated_at: str = Field(..., description="更新时间 ISO")
    status: str = Field(..., description="当前状态")


class PageStatusResponse(BaseModel):
    id: str = Field(..., description="页面 UUID")
    relative_path: str = Field(..., description="页面路径")
    updated_at: str = Field(..., description="更新时间 ISO")
    status: str = Field(..., description="当前状态")


class SearchResponse(BaseModel):
    page_path: str = Field(..., description="页面路径")
    title: str = Field(..., description="页面标题")
    score: float = Field(..., description="TF-IDF 得分")
    highlights: list[str] = Field(default_factory=list, description="高亮片段")


# ---------------------------------------------------------------------------
# Dependency injection helper
# ---------------------------------------------------------------------------

_global_index_service: IndexService | None = None


def set_index_service(index_service: IndexService) -> None:
    """设置全局 IndexService 实例（由 main.py 在启动时注入）."""
    global _global_index_service
    _global_index_service = index_service


def get_page_service() -> PageService:
    """获取 PageService 实例（使用全局 IndexService，未设置则回退到本地构建）."""
    data_dir = os.environ.get(
        "LLM_WIKI_DATA_DIR", str(Path(__file__).resolve().parents[3] / "data")
    )
    wiki_fs = WikiFS(data_dir)
    if _global_index_service is not None:
        return PageService(wiki_fs, _global_index_service)

    # 回退：本地构建（开发测试等场景）
    index_service = IndexService()
    for wiki in wiki_fs.list_wikis():
        index_service.build_from_wiki(wiki.base_path, wiki.slug)
    return PageService(wiki_fs, index_service)


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


@router.get("/{wiki_id}/pages", response_model=PageListResponse)
async def list_pages(
    wiki_id: str,
    type: Optional[str] = Query(
        None, description="过滤页面类型: entity | concept | synthesis | all"
    ),
    search: Optional[str] = Query(None, description="关键词搜索"),
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(50, ge=1, le=200, description="每页数量"),
) -> PageListResponse:
    """获取 wiki 页面列表.

    支持按类型过滤和关键词搜索。结果从内存索引直接返回，O(1) 查询。
    """
    service = get_page_service()
    try:
        result = service.list_pages(
            wiki_id=wiki_id,
            page_type=type,
            search=search,
            page=page,
            page_size=page_size,
        )
        return PageListResponse(**result)
    except PageNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.get("/{wiki_id}/pages/search", response_model=list[SearchResponse])
async def search_pages(
    wiki_id: str,
    q: str = Query(..., description="搜索关键词"),
    top_k: int = Query(10, ge=1, le=100, description="返回结果数"),
) -> list[SearchResponse]:
    """Wiki 级全文搜索.

    基于内存倒排索引的 TF-IDF 搜索，返回按相关性排序的结果。
    """
    service = get_page_service()
    try:
        results = service.search(wiki_id, query=q, top_k=top_k)
        return [SearchResponse(**r) for r in results]
    except PageNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.get("/{wiki_id}/pages/{page_path:path}", response_model=PageDetailResponse)
async def get_page(wiki_id: str, page_path: str) -> PageDetailResponse:
    """获取页面详情（含完整内容和 incoming_links）.

    page_path 为相对 pages/ 的路径，如 "entities/Transformer.md"。
    """
    service = get_page_service()
    try:
        result = service.get_page(wiki_id, page_path)
        return PageDetailResponse(**result)
    except PageNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.put("/{wiki_id}/pages/{page_path:path}", response_model=PageSaveResponse)
async def save_page(
    wiki_id: str,
    page_path: str,
    request: PageSaveRequest,
) -> PageSaveResponse:
    """保存页面编辑.

    保存后自动设置 status='protected'。
    如果文件 mtime 与 expected_mtime 不匹配，返回 409 并发编辑错误。
    如果页面状态为 locked，返回 403。
    """
    service = get_page_service()
    try:
        result = service.save_page(
            wiki_id=wiki_id,
            page_path=page_path,
            content=request.content,
            frontmatter_updates=request.frontmatter,
            expected_mtime=request.expected_mtime,
        )
        return PageSaveResponse(**result)
    except PageNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except PageLockedError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except ConcurrentEditError as exc:
        raise HTTPException(
            status_code=409,
            detail={
                "message": str(exc),
                "latest_content": exc.latest_content,
            },
        )


@router.post(
    "/{wiki_id}/pages/{page_path:path}/lock", response_model=PageStatusResponse
)
async def lock_page(wiki_id: str, page_path: str) -> PageStatusResponse:
    """锁定页面（normal → locked）.

    锁定后 LLM 在 Ingest/Lint 流程中对该页面只读。
    """
    service = get_page_service()
    try:
        result = service.lock_page(wiki_id, page_path)
        return PageStatusResponse(**result)
    except PageNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post(
    "/{wiki_id}/pages/{page_path:path}/unlock", response_model=PageStatusResponse
)
async def unlock_page(wiki_id: str, page_path: str) -> PageStatusResponse:
    """解锁页面（locked → normal 或 protected → normal）."""
    service = get_page_service()
    try:
        result = service.unlock_page(wiki_id, page_path)
        return PageStatusResponse(**result)
    except PageNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
