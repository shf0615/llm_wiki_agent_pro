"""WikiService —— Wiki CRUD、回收站管理、健康检查.

参照架构文档 §3.2 WikiService 职责 + §10.1.1 接口契约 + §6.7 数据生命周期.
"""

from __future__ import annotations

import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import yaml

from llm_wiki.config import ConfigManager
from llm_wiki.fs import WikiFS, WikiNotFoundError
from llm_wiki.models import WikiInfo


# ---------------------------------------------------------------------- #
#  异常
# ---------------------------------------------------------------------- #


class WikiServiceError(Exception):
    """WikiService 基础异常."""


class WikiNameExistsError(WikiServiceError):
    """Wiki 名称已存在（slug 冲突）."""


class InvalidWikiNameError(WikiServiceError):
    """Wiki 名称格式非法."""


class WikiNotFoundServiceError(WikiServiceError):
    """Wiki 不存在."""


# ---------------------------------------------------------------------- #
#  WikiService
# ---------------------------------------------------------------------- #


class WikiService:
    """Wiki 生命周期管理服务.

    职责：
    - Wiki CRUD（创建、删除、恢复、列表）
    - 默认 Schema 模板（default / research / empty）
    - 回收站管理（列出、永久删除）
    - 健康检查
    - 统计信息（page_count、source_count、last_activity）
    """

    VALID_TEMPLATES = {"default", "research", "empty"}
    NAME_MIN_LENGTH = 2
    NAME_MAX_LENGTH = 50
    TRASH_RETENTION_DAYS = 30

    def __init__(
        self,
        data_dir: Path | str,
        index_service: Optional[object] = None,
    ) -> None:
        """初始化 WikiService.

        Args:
            data_dir: 数据根目录.
            index_service: 可选的索引服务，用于实时统计 page_count.
        """
        self.data_dir = Path(data_dir)
        self.fs = WikiFS(self.data_dir)
        self.index_service = index_service
        self.config_manager = ConfigManager(self.data_dir)

    # ------------------------------------------------------------------ #
    #  Wiki CRUD
    # ------------------------------------------------------------------ #

    def create_wiki(self, name: str, template: str = "default") -> WikiInfo:
        """创建新 Wiki.

        Args:
            name: Wiki 名称（2-50 字符）.
            template: 初始模板，可选 'default' | 'research' | 'empty'.

        Returns:
            WikiInfo: 新创建的 Wiki 信息.

        Raises:
            InvalidWikiNameError: 名称格式非法.
            WikiNameExistsError: 名称已存在（slug 冲突）.
        """
        # 名称校验
        name = name.strip()
        if not name:
            raise InvalidWikiNameError("Wiki 名称不能为空")
        if len(name) < self.NAME_MIN_LENGTH:
            raise InvalidWikiNameError(
                f"Wiki 名称至少 {self.NAME_MIN_LENGTH} 个字符"
            )
        if len(name) > self.NAME_MAX_LENGTH:
            raise InvalidWikiNameError(
                f"Wiki 名称最多 {self.NAME_MAX_LENGTH} 个字符"
            )

        # 模板校验
        if template not in self.VALID_TEMPLATES:
            template = "default"

        # 检查 slug 是否已存在（拒绝重复，不自动加后缀）
        slug = self.fs.slugify(name)
        if (self.fs.wikis_dir / slug).exists():
            raise WikiNameExistsError(f"Wiki 名称已存在: {name} (slug: {slug})")

        # 创建目录结构
        paths = self.fs.create_wiki(name, template=template)

        # 生成 UUID 并写入 wiki 元数据
        wiki_id = str(uuid.uuid4())
        wiki_meta = {
            "id": wiki_id,
            "name": name,
            "slug": paths.slug,
            "template": template,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        meta_path = paths.meta_dir / "wiki-info.yaml"
        self.fs.safe_write(meta_path, yaml.safe_dump(wiki_meta, sort_keys=False, allow_unicode=True))

        return WikiInfo(
            id=wiki_id,
            name=name,
            slug=paths.slug,
            base_path=str(paths.base_path),
            page_count=0,
            source_count=0,
            last_activity=None,
            created_at=datetime.now(timezone.utc),
        )

    def get_wiki(self, wiki_id: str) -> WikiInfo:
        """获取单个 Wiki 信息.

        Args:
            wiki_id: Wiki 的 slug（文件系统标识符）.

        Returns:
            WikiInfo: Wiki 详细信息（含统计）.

        Raises:
            WikiNotFoundServiceError: Wiki 不存在.
        """
        try:
            paths = self.fs.get_wiki(wiki_id)
        except WikiNotFoundError as exc:
            raise WikiNotFoundServiceError(str(exc)) from exc

        return self._build_wiki_info(paths)

    def list_wikis(self) -> list[WikiInfo]:
        """列出所有 Wiki（含统计信息）.

        Returns:
            list[WikiInfo]: 所有 Wiki 的列表.
        """
        paths_list = self.fs.list_wikis()
        return [self._build_wiki_info(paths) for paths in paths_list]

    def delete_wiki(self, wiki_id: str) -> Path:
        """删除 Wiki（移入 trash/，保留 30 天）.

        Args:
            wiki_id: Wiki 的 slug.

        Returns:
            Path: trash 中的路径.

        Raises:
            WikiNotFoundServiceError: Wiki 不存在.
        """
        try:
            return self.fs.delete_wiki(wiki_id)
        except WikiNotFoundError as exc:
            raise WikiNotFoundServiceError(str(exc)) from exc

    def recover_wiki(self, trash_name: str) -> WikiInfo:
        """从 trash/ 恢复 Wiki.

        Args:
            trash_name: trash 中的目录名（如 'ai-research-20260430-120000'）.

        Returns:
            WikiInfo: 恢复后的 Wiki 信息.

        Raises:
            WikiNotFoundServiceError: trash 条目不存在.
        """
        trash_path = self.fs.trash_dir / trash_name
        if not trash_path.exists():
            raise WikiNotFoundServiceError(f"Trash entry not found: {trash_name}")

        try:
            paths = self.fs.recover_wiki(trash_path)
        except WikiNotFoundError as exc:
            raise WikiNotFoundServiceError(str(exc)) from exc

        return self._build_wiki_info(paths)

    # ------------------------------------------------------------------ #
    #  回收站管理
    # ------------------------------------------------------------------ #

    def list_trash(self) -> list[dict]:
        """列出回收站中的所有 Wiki.

        Returns:
            list[dict]: 每个条目包含 trash_name、original_slug、deleted_at、
                        以及原始 wiki 信息（如果可解析）.
        """
        trash_entries = self.fs.list_trash()
        results: list[dict] = []

        for entry in trash_entries:
            trash_name = entry.name
            # 从 trash 名称解析原始 slug 和删除时间
            # 格式: {slug}-{YYYYMMDD}-{HHMMSS}
            import re
            m = re.search(r'-(\d{8})-(\d{6})$', trash_name)
            if m:
                original_slug = trash_name[:m.start()]
                deleted_at_str = f"{m.group(1)[:4]}-{m.group(1)[4:6]}-{m.group(1)[6:8]} " \
                                 f"{m.group(2)[:2]}:{m.group(2)[2:4]}:{m.group(2)[4:6]}"
            else:
                original_slug = trash_name
                deleted_at_str = "unknown"

            # 尝试读取原始 wiki 信息
            wiki_info: Optional[WikiInfo] = None
            meta_path = entry / ".wiki-meta" / "wiki-info.yaml"
            if meta_path.exists():
                try:
                    raw = meta_path.read_text(encoding="utf-8")
                    meta = yaml.safe_load(raw) or {}
                    wiki_info = WikiInfo(
                        id=meta.get("id", "unknown"),
                        name=meta.get("name", original_slug),
                        slug=original_slug,
                        base_path=str(entry),
                        page_count=0,
                        source_count=0,
                        last_activity=None,
                        created_at=datetime.now(timezone.utc),
                    )
                except Exception:
                    pass

            results.append({
                "trash_name": trash_name,
                "original_slug": original_slug,
                "deleted_at": deleted_at_str,
                "wiki": wiki_info,
            })

        return results

    def permanently_delete_trash(self, trash_name: str) -> None:
        """永久删除回收站中的 Wiki.

        Args:
            trash_name: trash 中的目录名.

        Raises:
            WikiNotFoundServiceError: trash 条目不存在.
        """
        trash_path = self.fs.trash_dir / trash_name
        if not trash_path.exists():
            raise WikiNotFoundServiceError(f"Trash entry not found: {trash_name}")

        self.fs.permanently_delete_trash(trash_path)

    # ------------------------------------------------------------------ #
    #  健康检查
    # ------------------------------------------------------------------ #

    def health_check(self) -> dict:
        """返回系统健康状态.

        Returns:
            dict: 包含 status、wiki_count、index_ready、version、disk_free_gb.
        """
        wiki_count = len(self.fs.list_wikis())
        index_ready = self.index_service is not None

        # 磁盘空间
        try:
            stat = os.statvfs(self.data_dir)
            disk_free_gb = round((stat.f_bavail * stat.f_frsize) / (1024 ** 3), 2)
        except OSError:
            disk_free_gb = -1.0

        return {
            "status": "ok",
            "wiki_count": wiki_count,
            "index_ready": index_ready,
            "version": "0.1.0",
            "disk_free_gb": disk_free_gb,
        }

    # ------------------------------------------------------------------ #
    #  内部辅助
    # ------------------------------------------------------------------ #

    def _build_wiki_info(self, paths: object) -> WikiInfo:
        """从 WikiPaths 构建 WikiInfo（含实时统计）."""
        # 读取 wiki 元数据
        meta_path = paths.meta_dir / "wiki-info.yaml"
        wiki_id = paths.slug
        name = paths.slug
        created_at = datetime.now(timezone.utc)

        if meta_path.exists():
            try:
                raw = meta_path.read_text(encoding="utf-8")
                meta = yaml.safe_load(raw) or {}
                wiki_id = meta.get("id", paths.slug)
                name = meta.get("name", paths.slug)
                created_str = meta.get("created_at")
                if created_str:
                    created_at = datetime.fromisoformat(created_str.replace("Z", "+00:00"))
            except Exception:
                pass

        # page_count: 优先从内存索引获取，否则统计文件
        page_count = self._count_pages(paths)

        # source_count: 从 source-registry.yaml 或 sources/ 目录统计
        source_count = self._count_sources(paths)

        # last_activity: 从 log.md 最后一条记录获取
        last_activity = self._get_last_activity(paths)

        return WikiInfo(
            id=wiki_id,
            name=name,
            slug=paths.slug,
            base_path=str(paths.base_path),
            page_count=page_count,
            source_count=source_count,
            last_activity=last_activity,
            created_at=created_at,
        )

    def _count_pages(self, paths: object) -> int:
        """统计 wiki 页面数."""
        # 优先使用内存索引
        if self.index_service is not None:
            try:
                pages = self.index_service.get_pages_by_wiki(paths.slug)
                return len(pages)
            except Exception:
                pass

        # 回退到文件统计
        pages_dir = paths.pages_dir
        if not pages_dir.exists():
            return 0
        return sum(1 for _ in pages_dir.rglob("*.md"))

    def _count_sources(self, paths: object) -> int:
        """统计 source 数量."""
        # 优先从 source-registry.yaml 读取
        registry_path = paths.meta_dir / "source-registry.yaml"
        if registry_path.exists():
            try:
                raw = registry_path.read_text(encoding="utf-8")
                data = yaml.safe_load(raw) or {}
                sources = data.get("sources", [])
                return len(sources)
            except Exception:
                pass

        # 回退到文件统计
        sources_dir = paths.sources_dir
        if not sources_dir.exists():
            return 0
        return sum(1 for f in sources_dir.iterdir() if f.is_file())

    def _get_last_activity(self, paths: object) -> Optional[datetime]:
        """从 log.md 获取最后活动时间."""
        log_path = paths.log_path
        if not log_path.exists():
            return None

        try:
            content = log_path.read_text(encoding="utf-8")
            lines = [line.strip() for line in content.splitlines() if line.strip()]
            if not lines:
                return None

            # 找最后一条带时间戳的记录
            # 格式: "- [2026-04-15 10:30:00] ..." 或 "- [2026-04-15T10:30:00+00:00] ..."
            import re
            for line in reversed(lines):
                m = re.search(r'\[(\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2})', line)
                if m:
                    ts_str = m.group(1).replace(" ", "T")
                    try:
                        return datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
                    except ValueError:
                        continue
            return None
        except Exception:
            return None
