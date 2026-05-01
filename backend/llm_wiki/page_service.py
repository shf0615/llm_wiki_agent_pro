"""PageService —— 页面读取、用户编辑、保护状态管理、FTS 搜索、内部链接解析.

参照架构文档 §3.2 PageService 职责 + §10.1.6 接口契约 + §6.2 状态机 + §10.4 编码规范.
"""

from __future__ import annotations

import os
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import yaml

from llm_wiki.fs import WikiFS, WikiNotFoundError
from llm_wiki.memory_index import IndexService
from llm_wiki.models import PageInfo, SearchResult


# ---------------------------------------------------------------------------
# 内部链接正则：[[page-path]] 或 [[page-path|显示文本]]
# ---------------------------------------------------------------------------
_WIKI_LINK_RE = re.compile(r"\[\[([^|\]]+)(?:\|[^\]]*)?\]\]")


class PageServiceError(Exception):
    """PageService 基础异常."""


class PageNotFoundError(PageServiceError):
    """页面不存在 (HTTP 404)."""


class PageLockedError(PageServiceError):
    """页面已锁定，禁止编辑 (HTTP 403)."""


class ConcurrentEditError(PageServiceError):
    """并发编辑检测——文件已被修改 (HTTP 409).

    携带 latest_content 字段供调用方返回最新版本.
    """

    def __init__(self, message: str, latest_content: str = "") -> None:
        super().__init__(message)
        self.latest_content = latest_content


class PageService:
    """页面服务.

    职责：
    - 页面读取（从文件系统读取 markdown，解析 frontmatter）
    - 用户编辑（PUT 保存完整 markdown，自动设置 status='protected'）
    - 保护状态管理（normal ↔ protected ↔ locked）
    - FTS 搜索（调用 MemoryIndex.search）
    - 内部链接解析（从 markdown 提取 [[...]] 链接）
    - 页面列表（从内存索引 page_info 返回，支持分页/过滤）
    - 并发编辑检测（基于文件 mtime）
    """

    def __init__(self, wiki_fs: WikiFS, index_service: IndexService) -> None:
        self.wiki_fs = wiki_fs
        self.index = index_service

    # ------------------------------------------------------------------ #
    #  辅助方法
    # ------------------------------------------------------------------ #

    def _get_wiki_paths(self, wiki_id: str) -> Path:
        """获取 wiki 根目录路径，不存在时抛出 WikiNotFoundError."""
        try:
            paths = self.wiki_fs.get_wiki(wiki_id)
            return paths.base_path
        except WikiNotFoundError:
            raise PageNotFoundError(f"Wiki not found: {wiki_id}")

    def _get_wiki_slug(self, wiki_id: str) -> str:
        """获取 wiki 的 slug（用于索引过滤）."""
        try:
            paths = self.wiki_fs.get_wiki(wiki_id)
            return paths.slug
        except WikiNotFoundError:
            raise PageNotFoundError(f"Wiki not found: {wiki_id}")

    def _page_file_path(self, wiki_path: Path, page_path: str) -> Path:
        """将 API page_path 转换为文件系统绝对路径.

        page_path 为相对 pages/ 的路径，如 "entities/Transformer.md".
        特殊文件（schema.md, index.md, log.md）直接映射到 wiki 根目录.
        """
        # 规范化路径分隔符
        page_path = page_path.replace("\\", "/")
        # 防御路径遍历
        if ".." in page_path.split("/"):
            raise PageServiceError(f"Invalid page path: {page_path}")
        # 特殊文件直接映射到 wiki 根目录
        if page_path in ("schema.md", "index.md", "log.md"):
            return wiki_path / page_path
        return wiki_path / "pages" / page_path

    @staticmethod
    def _extract_frontmatter(content: str) -> tuple[dict, str]:
        """从 markdown 提取 frontmatter 和正文.

        返回 (frontmatter_dict, body).
        """
        if content.startswith("---"):
            parts = content.split("---", 2)
            if len(parts) >= 3:
                try:
                    fm = yaml.safe_load(parts[1]) or {}
                    body = parts[2]
                    return fm, body
                except Exception:
                    pass
        return {}, content

    @staticmethod
    def _build_markdown(frontmatter: dict, body: str) -> str:
        """将 frontmatter 和正文组装为完整 markdown."""
        if not frontmatter:
            return body
        fm_yaml = yaml.safe_dump(frontmatter, allow_unicode=True, sort_keys=False)
        # 确保 yaml 以换行结尾，frontmatter 分隔符正确
        if not fm_yaml.endswith("\n"):
            fm_yaml += "\n"
        return f"---\n{fm_yaml}---\n{body}"

    @staticmethod
    def _parse_wiki_links(content: str) -> list[str]:
        """解析 markdown 中的 [[page-path|标题]] 内部链接."""
        links: list[str] = []
        seen: set[str] = set()
        for match in _WIKI_LINK_RE.finditer(content):
            page_path = match.group(1).strip()
            page_path = page_path.replace("\\", "/")
            if not page_path.endswith(".md"):
                page_path += ".md"
            if page_path not in seen:
                seen.add(page_path)
                links.append(page_path)
        return links

    def _file_mtime(self, path: Path) -> float:
        """获取文件修改时间，文件不存在返回 0."""
        if path.exists():
            return path.stat().st_mtime
        return 0.0

    def _read_page(self, file_path: Path) -> tuple[str, dict, str]:
        """读取页面文件，返回 (完整内容, frontmatter, 正文).

        文件不存在时抛出 PageNotFoundError.
        """
        if not file_path.exists():
            raise PageNotFoundError(f"Page not found: {file_path}")
        content = file_path.read_text(encoding="utf-8")
        frontmatter, body = self._extract_frontmatter(content)
        return content, frontmatter, body

    def _to_page_dict(self, info: PageInfo, wiki_path: Path) -> dict:
        """将 PageInfo 转为 API 响应字典（含 incoming_links）."""
        # incoming_links 从内存索引实时获取
        incoming = []
        if info.relative_path in self.index.index.link_graph:
            incoming = list(self.index.index.link_graph[info.relative_path].incoming)

        return {
            "id": info.id,
            "relative_path": info.relative_path,
            "title": info.title,
            "content": None,  # 列表接口不返回 content
            "page_type": info.page_type,
            "status": info.status,
            "source_refs": info.source_refs,
            "outgoing_links": info.outgoing_links,
            "incoming_links": incoming,
            "word_count": info.word_count,
            "frontmatter": info.frontmatter,
            "created_at": info.created_at.isoformat() if info.created_at else None,
            "updated_at": info.updated_at.isoformat() if info.updated_at else None,
        }

    # ------------------------------------------------------------------ #
    #  页面读取
    # ------------------------------------------------------------------ #

    def get_page(self, wiki_id: str, page_path: str) -> dict:
        """获取页面详情（含完整内容和 incoming_links）.

        Args:
            wiki_id: wiki slug
            page_path: 相对 pages/ 的路径，如 "entities/Transformer.md"

        Returns:
            页面详情字典

        Raises:
            PageNotFoundError: 页面或 wiki 不存在
        """
        wiki_path = self._get_wiki_paths(wiki_id)
        file_path = self._page_file_path(wiki_path, page_path)

        content, frontmatter, body = self._read_page(file_path)

        # 从内存索引获取元数据（如果已索引）
        info = self.index.get_page_info(page_path)
        if info is None:
            # 未索引时实时解析
            title = frontmatter.get("title", "")
            if not title:
                m = re.search(r"^#\s+(.+)$", content, re.MULTILINE)
                title = m.group(1).strip() if m else "Untitled"
            page_type = frontmatter.get("type", "normal")
            status = frontmatter.get("status", "normal")
            source_refs = frontmatter.get("sources", []) or []
            if isinstance(source_refs, str):
                source_refs = [source_refs]
            outgoing = self._parse_wiki_links(content)
            info = PageInfo(
                id=frontmatter.get("id", str(uuid.uuid4())),
                wiki_id=wiki_id,
                relative_path=page_path,
                title=title,
                page_type=page_type,
                status=status,
                source_refs=source_refs,
                outgoing_links=outgoing,
                incoming_links=[],
                word_count=len(content),
                frontmatter=frontmatter,
                created_at=datetime.now(timezone.utc),
                updated_at=datetime.now(timezone.utc),
            )

        incoming = []
        if page_path in self.index.index.link_graph:
            incoming = list(self.index.index.link_graph[page_path].incoming)

        return {
            "id": info.id,
            "relative_path": page_path,
            "title": info.title,
            "content": content,
            "page_type": info.page_type,
            "status": info.status,
            "source_refs": info.source_refs,
            "outgoing_links": info.outgoing_links,
            "incoming_links": incoming,
            "word_count": info.word_count,
            "frontmatter": info.frontmatter,
            "created_at": info.created_at.isoformat() if info.created_at else None,
            "updated_at": info.updated_at.isoformat() if info.updated_at else None,
        }

    # ------------------------------------------------------------------ #
    #  页面列表
    # ------------------------------------------------------------------ #

    def list_pages(
        self,
        wiki_id: str,
        page_type: Optional[str] = None,
        search: Optional[str] = None,
        page: int = 1,
        page_size: int = 50,
    ) -> dict:
        """获取页面列表，支持类型过滤和关键词搜索.

        Args:
            wiki_id: wiki slug
            page_type: 过滤页面类型（entity/concept/synthesis/all）
            search: 关键词搜索（调用 MemoryIndex.search）
            page: 页码（从 1 开始）
            page_size: 每页数量（最大 200）

        Returns:
            { total, page, page_size, items: [PageInfo...] }
        """
        wiki_path = self._get_wiki_paths(wiki_id)
        wiki_slug = self._get_wiki_slug(wiki_id)
        page_size = min(max(page_size, 1), 200)
        page = max(page, 1)

        # 从内存索引获取该 wiki 的所有页面（使用 slug 过滤，因为索引中存储的是 slug）
        all_pages = self.index.get_pages_by_wiki(wiki_slug)

        # 类型过滤
        if page_type and page_type != "all":
            all_pages = [p for p in all_pages if p.page_type == page_type]

        # 关键词搜索
        if search:
            search_results = self.index.search(search, top_k=200)
            # search 返回的是所有 wiki 的结果，需要过滤到当前 wiki
            search_paths = {r.page_path for r in search_results}
            all_pages = [p for p in all_pages if p.relative_path in search_paths]
            # 按搜索得分排序
            score_map = {r.page_path: r.score for r in search_results}
            all_pages.sort(key=lambda p: score_map.get(p.relative_path, 0), reverse=True)
        else:
            # 默认按 updated_at 倒序（统一处理 naive/aware datetime）
            def _dt_key(p: PageInfo) -> float:
                dt = p.updated_at
                if dt is None:
                    return 0.0
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                return dt.timestamp()
            all_pages.sort(key=_dt_key, reverse=True)

        total = len(all_pages)
        start = (page - 1) * page_size
        end = start + page_size
        paginated = all_pages[start:end]

        return {
            "total": total,
            "page": page,
            "page_size": page_size,
            "items": [self._to_page_dict(p, wiki_path) for p in paginated],
        }

    # ------------------------------------------------------------------ #
    #  用户编辑（PUT）
    # ------------------------------------------------------------------ #

    def save_page(
        self,
        wiki_id: str,
        page_path: str,
        content: str,
        frontmatter_updates: Optional[dict] = None,
        expected_mtime: Optional[float] = None,
    ) -> dict:
        """保存页面编辑，自动设置 status='protected'.

        Args:
            wiki_id: wiki slug
            page_path: 相对 pages/ 的路径
            content: 完整 markdown 内容
            frontmatter_updates: 可选的 frontmatter 更新
            expected_mtime: 客户端读取时的文件 mtime，用于并发检测

        Returns:
            更新后的页面摘要

        Raises:
            PageNotFoundError: wiki 不存在
            PageLockedError: 页面已锁定
            ConcurrentEditError: 文件已被其他客户端修改
        """
        wiki_path = self._get_wiki_paths(wiki_id)
        file_path = self._page_file_path(wiki_path, page_path)

        # 检查现有页面状态
        existing_status = "normal"
        existing_frontmatter: dict = {}
        existing_content = ""
        if file_path.exists():
            existing_content, existing_frontmatter, _ = self._read_page(file_path)
            existing_status = existing_frontmatter.get("status", "normal")

            # 并发编辑检测
            current_mtime = self._file_mtime(file_path)
            if expected_mtime is not None and abs(current_mtime - expected_mtime) > 0.001:
                # 文件已被修改，返回最新内容
                raise ConcurrentEditError(
                    "Page has been modified by another session. Please review the latest version.",
                    latest_content=existing_content,
                )

            # 锁定检查：locked 状态禁止编辑
            if existing_status == "locked":
                raise PageLockedError(f"Page is locked: {page_path}. Please unlock before editing.")

        # 解析新内容的 frontmatter
        new_frontmatter, body = self._extract_frontmatter(content)

        # 合并 frontmatter：保留原 frontmatter，用新内容覆盖，再应用 updates
        merged_frontmatter = {**existing_frontmatter, **new_frontmatter}
        if frontmatter_updates:
            merged_frontmatter.update(frontmatter_updates)

        # 自动设置 status = 'protected'（用户编辑后自动保护）
        merged_frontmatter["status"] = "protected"

        # 更新 updated 时间
        now = datetime.now(timezone.utc)
        merged_frontmatter["updated"] = now.strftime("%Y-%m-%d")

        # 确保 id 存在
        if "id" not in merged_frontmatter:
            merged_frontmatter["id"] = existing_frontmatter.get("id", str(uuid.uuid4()))

        # 重新组装 markdown
        final_content = self._build_markdown(merged_frontmatter, body)

        # 原子写入
        self.wiki_fs.safe_write(file_path, final_content)

        # 更新内存索引
        self.index.update_page(page_path, final_content, merged_frontmatter, wiki_id)

        # Git 提交（用户编辑前缀）
        try:
            self.wiki_fs.git_commit(wiki_path, f"Edit page: {page_path}", author="user")
        except Exception:
            # git 提交失败不阻断主流程
            pass

        # 返回摘要
        return {
            "id": merged_frontmatter["id"],
            "relative_path": page_path,
            "updated_at": now.isoformat(),
            "status": "protected",
        }

    # ------------------------------------------------------------------ #
    #  保护状态管理
    # ------------------------------------------------------------------ #

    def _set_page_status(self, wiki_id: str, page_path: str, new_status: str) -> dict:
        """设置页面状态（内部通用方法）.

        Args:
            wiki_id: wiki slug
            page_path: 相对 pages/ 的路径
            new_status: 目标状态（normal / protected / locked）

        Returns:
            更新后的页面摘要
        """
        wiki_path = self._get_wiki_paths(wiki_id)
        file_path = self._page_file_path(wiki_path, page_path)

        if not file_path.exists():
            raise PageNotFoundError(f"Page not found: {page_path}")

        content, frontmatter, body = self._read_page(file_path)
        frontmatter["status"] = new_status

        now = datetime.now(timezone.utc)
        frontmatter["updated"] = now.strftime("%Y-%m-%d")

        final_content = self._build_markdown(frontmatter, body)
        self.wiki_fs.safe_write(file_path, final_content)

        # 更新内存索引
        self.index.update_page(page_path, final_content, frontmatter, wiki_id)

        # Git 提交
        try:
            action = "lock" if new_status == "locked" else "unlock"
            self.wiki_fs.git_commit(wiki_path, f"{action} page: {page_path}", author="user")
        except Exception:
            pass

        return {
            "id": frontmatter.get("id", ""),
            "relative_path": page_path,
            "updated_at": now.isoformat(),
            "status": new_status,
        }

    def lock_page(self, wiki_id: str, page_path: str) -> dict:
        """锁定页面（normal → locked）.

        Raises:
            PageNotFoundError: 页面不存在
        """
        return self._set_page_status(wiki_id, page_path, "locked")

    def unlock_page(self, wiki_id: str, page_path: str) -> dict:
        """解锁页面（locked → normal 或 protected → normal）.

        Raises:
            PageNotFoundError: 页面不存在
        """
        return self._set_page_status(wiki_id, page_path, "normal")

    # ------------------------------------------------------------------ #
    #  FTS 搜索
    # ------------------------------------------------------------------ #

    def search(self, wiki_id: str, query: str, top_k: int = 10) -> list[dict]:
        """Wiki 级全文搜索.

        Args:
            wiki_id: wiki slug
            query: 搜索关键词
            top_k: 返回结果数

        Returns:
            搜索结果列表（含高亮片段）
        """
        # 先确保 wiki 存在
        self._get_wiki_paths(wiki_id)
        wiki_slug = self._get_wiki_slug(wiki_id)

        results = self.index.search(query, top_k=top_k)

        # 过滤到当前 wiki 的页面
        output: list[dict] = []
        for r in results:
            info = self.index.get_page_info(r.page_path)
            if info and info.wiki_id == wiki_slug:
                output.append({
                    "page_path": r.page_path,
                    "title": r.title,
                    "score": r.score,
                    "highlights": r.highlights,
                })

        return output

    # ------------------------------------------------------------------ #
    #  内部链接解析（供外部使用）
    # ------------------------------------------------------------------ #

    def parse_links(self, content: str) -> list[str]:
        """从 markdown 内容中提取内部链接.

        Returns:
            去重后的页面路径列表（含 .md 后缀）
        """
        return self._parse_wiki_links(content)

    # ------------------------------------------------------------------ #
    #  页面创建（供工作流/Ingest 使用）
    # ------------------------------------------------------------------ #

    def create_page(
        self,
        wiki_id: str,
        page_path: str,
        content: str,
        frontmatter: Optional[dict] = None,
    ) -> dict:
        """创建新页面（供 Ingest/Query 归档等工作流使用）.

        Args:
            wiki_id: wiki slug
            page_path: 相对 pages/ 的路径
            content: 完整 markdown 内容
            frontmatter: 可选 frontmatter（会注入 id/created/updated/status）

        Returns:
            页面摘要
        """
        wiki_path = self._get_wiki_paths(wiki_id)
        file_path = self._page_file_path(wiki_path, page_path)

        if file_path.exists():
            raise PageServiceError(f"Page already exists: {page_path}")

        fm = dict(frontmatter) if frontmatter else {}
        now = datetime.now(timezone.utc)

        if "id" not in fm:
            fm["id"] = str(uuid.uuid4())
        if "created" not in fm:
            fm["created"] = now.strftime("%Y-%m-%d")
        fm["updated"] = now.strftime("%Y-%m-%d")
        if "status" not in fm:
            fm["status"] = "normal"

        final_content = self._build_markdown(fm, content)
        self.wiki_fs.safe_write(file_path, final_content)

        # 更新内存索引
        self.index.add_page(page_path, final_content, fm, wiki_id)

        # Git 提交
        try:
            self.wiki_fs.git_commit(wiki_path, f"Create page: {page_path}", author="llm-wiki")
        except Exception:
            pass

        return {
            "id": fm["id"],
            "relative_path": page_path,
            "updated_at": now.isoformat(),
            "status": fm["status"],
        }

    def delete_page(self, wiki_id: str, page_path: str) -> None:
        """删除页面（从文件系统和索引中移除）.

        Args:
            wiki_id: wiki slug
            page_path: 相对 pages/ 的路径

        Raises:
            PageNotFoundError: 页面不存在
        """
        wiki_path = self._get_wiki_paths(wiki_id)
        file_path = self._page_file_path(wiki_path, page_path)

        if not file_path.exists():
            raise PageNotFoundError(f"Page not found: {page_path}")

        file_path.unlink()

        # 从内存索引移除
        self.index.remove_page(page_path)

        # Git 提交
        try:
            self.wiki_fs.git_commit(wiki_path, f"Delete page: {page_path}", author="llm-wiki")
        except Exception:
            pass
