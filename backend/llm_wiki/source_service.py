"""SourceService —— Source 上传、存储、元数据管理、删除影响分析.

参照架构文档 §3.2 SourceService 职责 + §10.1.2 接口契约 + §10.2.1 source-registry.yaml 格式.
"""

from __future__ import annotations

import mimetypes
import os
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import yaml

from llm_wiki.config import ConfigManager
from llm_wiki.fs import WikiFS, WikiNotFoundError
from llm_wiki.text_extractor import TextExtractor


# ---------------------------------------------------------------------- #
#  异常
# ---------------------------------------------------------------------- #


class SourceServiceError(Exception):
    """SourceService 基础异常."""


class SourceNotFoundError(SourceServiceError):
    """Source 不存在."""


class FileTooLargeError(SourceServiceError):
    """文件超过大小限制."""


class UnsupportedTypeError(SourceServiceError):
    """不支持的文件类型."""


class DiskSpaceError(SourceServiceError):
    """磁盘空间不足."""


# ---------------------------------------------------------------------- #
#  数据模型
# ---------------------------------------------------------------------- #


@dataclass
class SourceRecord:
    """Source 注册表中的单条记录."""

    id: str
    filename: str
    file_path: str
    file_size: int
    content_type: str
    extract_status: str
    extracted_text_path: Optional[str]
    page_count: Optional[int]
    created_at: str
    ingest_status: str = "pending"


@dataclass
class ImpactReport:
    """Source 删除影响报告."""

    source_id: str
    pages_to_delete: list[str]      # 页面 source_refs 仅包含此 source，删除 source 后应删除
    pages_to_update: list[str]      # 页面 source_refs 包含此 source 及其他 source，需修订
    orphaned_pages: list[str]       # 删除后可能变为孤立的页面（无 source_refs 且无入链）


# ---------------------------------------------------------------------- #
#  SourceService
# ---------------------------------------------------------------------- #


class SourceService:
    """Source 管理服务.

    职责：
    - Source 上传：保存到 sources/ 目录，文件名格式 {source-id}-{原始文件名}
    - 文本提取：调用 TextExtractor（预留接口）
    - 元数据管理：维护 .wiki-meta/source-registry.yaml
    - Source 列表：从 source-registry.yaml 读取
    - 删除 Source：分析 source_refs 关联的页面，生成影响报告
    - 文件限制：50MB 上限，类型白名单（pdf, md, txt, png, jpg）
    """

    # 文件类型白名单（扩展名）
    SUPPORTED_EXTENSIONS = {"pdf", "md", "txt", "png", "jpg", "jpeg"}
    # 扩展名到 MIME 类型的映射（补充系统 mimetypes 的不足）
    EXT_TO_MIME = {
        "pdf": "application/pdf",
        "md": "text/markdown",
        "txt": "text/plain",
        "png": "image/png",
        "jpg": "image/jpeg",
        "jpeg": "image/jpeg",
    }
    # 磁盘空间预留（MB）：上传前至少保留 100MB
    DISK_SPACE_RESERVE_MB = 100

    def __init__(self, data_dir: Path | str) -> None:
        """初始化 SourceService.

        Args:
            data_dir: 数据根目录.
        """
        self.data_dir = Path(data_dir)
        self.fs = WikiFS(self.data_dir)
        self.config_manager = ConfigManager(self.data_dir)
        self.text_extractor = TextExtractor()

    # ------------------------------------------------------------------ #
    #  Source 上传
    # ------------------------------------------------------------------ #

    def upload_source(
        self,
        wiki_id: str,
        filename: str,
        content: bytes,
        content_type: Optional[str] = None,
    ) -> SourceRecord:
        """上传 Source 文件到指定 Wiki.

        Args:
            wiki_id: Wiki 的 slug.
            filename: 原始文件名.
            content: 文件二进制内容.
            content_type: 可选的 MIME 类型.

        Returns:
            SourceRecord: 上传后的 source 记录.

        Raises:
            WikiNotFoundError: Wiki 不存在.
            FileTooLargeError: 文件超过 50MB.
            UnsupportedTypeError: 文件类型不在白名单中.
            DiskSpaceError: 磁盘空间不足.
        """
        # 获取 wiki 路径
        paths = self.fs.get_wiki(wiki_id)

        # 文件大小检查
        file_size = len(content)
        config = self.config_manager.load()
        max_size_mb = config.ingest.max_file_size_mb
        max_size_bytes = max_size_mb * 1024 * 1024

        if file_size > max_size_bytes:
            raise FileTooLargeError(
                f"File too large: {file_size / (1024 * 1024):.2f}MB (max {max_size_mb}MB)"
            )

        # 清理文件名
        safe_filename = self._sanitize_filename(filename)

        # 文件类型检查
        ext = self._get_extension(safe_filename)
        if ext not in self.SUPPORTED_EXTENSIONS:
            raise UnsupportedTypeError(
                f"Unsupported file type: '{ext}'. Supported: {', '.join(sorted(self.SUPPORTED_EXTENSIONS))}"
            )

        # 磁盘空间检查
        self._check_disk_space(file_size)

        # 生成 source ID
        source_id = f"src-{uuid.uuid4().hex[:12]}"

        # 构建存储文件名: {source-id}-{原始文件名}
        storage_filename = f"{source_id}-{safe_filename}"
        file_path = paths.sources_dir / storage_filename

        # 原子写入文件
        if self._is_text_file(ext):
            # 文本文件使用 safe_write 原子写入
            self.fs.safe_write(file_path, content.decode("utf-8"))
        else:
            # 二进制文件直接写入 bytes
            file_path.write_bytes(content)

        # 确定 MIME 类型
        if content_type is None:
            content_type = self.EXT_TO_MIME.get(ext, "application/octet-stream")

        # 创建 source 记录
        now = datetime.now(timezone.utc).isoformat()
        record = SourceRecord(
            id=source_id,
            filename=safe_filename,
            file_path=f"sources/{storage_filename}",
            file_size=file_size,
            content_type=content_type,
            extract_status="pending",
            ingest_status="pending",
            extracted_text_path=None,
            page_count=None,
            created_at=now,
        )

        # 更新注册表
        self._add_to_registry(paths.meta_dir, record)

        # 异步触发文本提取（预留接口，实际调用在 Ingest 时）
        # 这里仅更新状态为 pending，实际提取由调用方或工作流触发

        return record

    def extract_text(self, wiki_id: str, source_id: str) -> dict:
        """触发 Source 的文本提取.

        Args:
            wiki_id: Wiki 的 slug.
            source_id: Source ID.

        Returns:
            dict: 提取结果.

        Raises:
            SourceNotFoundError: Source 不存在.
        """
        paths = self.fs.get_wiki(wiki_id)
        record = self._get_record(paths.meta_dir, source_id)
        if record is None:
            raise SourceNotFoundError(f"Source not found: {source_id}")

        # 构建文件绝对路径
        file_path = paths.base_path / record.file_path
        if not file_path.exists():
            raise SourceNotFoundError(f"Source file not found: {record.file_path}")

        # 调用 TextExtractor
        result = self.text_extractor.extract(
            file_path=str(file_path),
            source_id=source_id,
            wiki_path=str(paths.base_path),
        )

        # 更新注册表状态
        if result.status == "done":
            record.extract_status = "done"
            record.extracted_text_path = result.text_path
            record.page_count = result.page_count
        else:
            record.extract_status = "failed"

        self._update_registry(paths.meta_dir, record)

        return {
            "source_id": source_id,
            "status": result.status,
            "extracted_text_path": result.text_path,
            "page_count": result.page_count,
            "word_count": result.word_count,
            "confidence": result.confidence,
            "error": result.error,
        }

    # ------------------------------------------------------------------ #
    #  Source 列表
    # ------------------------------------------------------------------ #

    def list_sources(self, wiki_id: str) -> list[SourceRecord]:
        """列出 Wiki 中的所有 Source.

        Args:
            wiki_id: Wiki 的 slug.

        Returns:
            list[SourceRecord]: Source 列表.

        Raises:
            WikiNotFoundError: Wiki 不存在.
        """
        paths = self.fs.get_wiki(wiki_id)
        return self._load_registry(paths.meta_dir)

    def get_source(self, wiki_id: str, source_id: str) -> SourceRecord:
        """获取单个 Source 信息.

        Args:
            wiki_id: Wiki 的 slug.
            source_id: Source ID.

        Returns:
            SourceRecord: Source 信息.

        Raises:
            SourceNotFoundError: Source 不存在.
            WikiNotFoundError: Wiki 不存在.
        """
        paths = self.fs.get_wiki(wiki_id)
        record = self._get_record(paths.meta_dir, source_id)
        if record is None:
            raise SourceNotFoundError(f"Source not found: {source_id}")
        return record

    # ------------------------------------------------------------------ #
    #  删除 Source（含影响分析）
    # ------------------------------------------------------------------ #

    def get_impact_report(self, wiki_id: str, source_id: str) -> ImpactReport:
        """生成 Source 删除的影响报告.

        扫描所有 pages/*.md 的 frontmatter 中的 source_refs 字段，
        分析哪些页面将受到影响.

        Args:
            wiki_id: Wiki 的 slug.
            source_id: Source ID.

        Returns:
            ImpactReport: 影响报告.

        Raises:
            SourceNotFoundError: Source 不存在.
            WikiNotFoundError: Wiki 不存在.
        """
        paths = self.fs.get_wiki(wiki_id)

        # 验证 source 存在
        record = self._get_record(paths.meta_dir, source_id)
        if record is None:
            raise SourceNotFoundError(f"Source not found: {source_id}")

        return self._analyze_impact(paths, source_id)

    def delete_source(self, wiki_id: str, source_id: str) -> dict:
        """删除 Source 及其关联数据.

        执行实际的删除操作：
        1. 删除 sources/ 中的文件
        2. 删除 .wiki-meta/extracted/ 中的提取文本
        3. 从 source-registry.yaml 中移除记录

        Args:
            wiki_id: Wiki 的 slug.
            source_id: Source ID.

        Returns:
            dict: 删除结果.

        Raises:
            SourceNotFoundError: Source 不存在.
            WikiNotFoundError: Wiki 不存在.
        """
        paths = self.fs.get_wiki(wiki_id)

        record = self._get_record(paths.meta_dir, source_id)
        if record is None:
            raise SourceNotFoundError(f"Source not found: {source_id}")

        # 删除 source 文件
        file_path = paths.base_path / record.file_path
        if file_path.exists():
            file_path.unlink()

        # 删除提取文本缓存
        if record.extracted_text_path:
            extracted_path = paths.base_path / record.extracted_text_path
            if extracted_path.exists():
                extracted_path.unlink()

        # 从注册表移除
        self._remove_from_registry(paths.meta_dir, source_id)

        return {
            "status": "deleted",
            "source_id": source_id,
            "filename": record.filename,
        }

    # ------------------------------------------------------------------ #
    #  内部辅助方法
    # ------------------------------------------------------------------ #

    @staticmethod
    def _get_extension(filename: str) -> str:
        """获取文件扩展名（小写，不含点）."""
        ext = Path(filename).suffix.lstrip(".").lower()
        if ext == "jpeg":
            ext = "jpg"
        return ext

    @staticmethod
    def _sanitize_filename(filename: str) -> str:
        """清理文件名，移除路径遍历风险."""
        # 只保留文件名部分，移除路径
        name = Path(filename).name
        # 移除控制字符和危险字符
        name = "".join(c for c in name if c.isprintable() and c not in "\x00\x01\x02\x03\x04\x05\x06\x07\x08\x0b\x0c\x0e\x0f")
        return name

    @staticmethod
    def _is_text_file(ext: str) -> bool:
        """判断是否为文本文件（可直接用 safe_write 写入）."""
        return ext in {"md", "txt"}

    def _check_disk_space(self, required_bytes: int) -> None:
        """检查磁盘空间是否充足.

        Args:
            required_bytes: 需要的字节数.

        Raises:
            DiskSpaceError: 磁盘空间不足.
        """
        try:
            stat = os.statvfs(self.data_dir)
            free_bytes = stat.f_bavail * stat.f_frsize
            reserve_bytes = self.DISK_SPACE_RESERVE_MB * 1024 * 1024
            if free_bytes < required_bytes + reserve_bytes:
                free_mb = free_bytes / (1024 * 1024)
                raise DiskSpaceError(
                    f"磁盘空间不足: 剩余 {free_mb:.1f}MB，需要至少 "
                    f"{(required_bytes + reserve_bytes) / (1024 * 1024):.1f}MB"
                )
        except OSError:
            # 无法获取磁盘信息时跳过检查
            pass

    # ------------------------------------------------------------------ #
    #  source-registry.yaml 操作
    # ------------------------------------------------------------------ #

    def _load_registry(self, meta_dir: Path) -> list[SourceRecord]:
        """从 source-registry.yaml 加载所有 source 记录."""
        registry_path = meta_dir / "source-registry.yaml"
        if not registry_path.exists():
            return []

        try:
            raw = registry_path.read_text(encoding="utf-8")
            data = yaml.safe_load(raw) or {}
            sources = data.get("sources", [])
            return [self._dict_to_record(s) for s in sources]
        except Exception:
            return []

    def _get_record(self, meta_dir: Path, source_id: str) -> Optional[SourceRecord]:
        """获取单个 source 记录."""
        records = self._load_registry(meta_dir)
        for record in records:
            if record.id == source_id:
                return record
        return None

    def _add_to_registry(self, meta_dir: Path, record: SourceRecord) -> None:
        """添加 source 记录到注册表."""
        records = self._load_registry(meta_dir)
        records.append(record)
        self._save_registry(meta_dir, records)

    def _update_registry(self, meta_dir: Path, record: SourceRecord) -> None:
        """更新 source 记录."""
        records = self._load_registry(meta_dir)
        for i, r in enumerate(records):
            if r.id == record.id:
                records[i] = record
                break
        self._save_registry(meta_dir, records)

    def _remove_from_registry(self, meta_dir: Path, source_id: str) -> None:
        """从注册表移除 source 记录."""
        records = self._load_registry(meta_dir)
        records = [r for r in records if r.id != source_id]
        self._save_registry(meta_dir, records)

    def _save_registry(self, meta_dir: Path, records: list[SourceRecord]) -> None:
        """保存 source 注册表到 YAML 文件（使用 WikiFS.safe_write 原子写入）."""
        registry_path = meta_dir / "source-registry.yaml"
        data = {
            "sources": [self._record_to_dict(r) for r in records],
        }
        content = yaml.safe_dump(data, sort_keys=False, allow_unicode=True)
        self.fs.safe_write(registry_path, content)

    @staticmethod
    def _record_to_dict(record: SourceRecord) -> dict:
        """SourceRecord 转字典."""
        return {
            "id": record.id,
            "filename": record.filename,
            "file_path": record.file_path,
            "file_size": record.file_size,
            "content_type": record.content_type,
            "extract_status": record.extract_status,
            "ingest_status": record.ingest_status,
            "extracted_text_path": record.extracted_text_path,
            "page_count": record.page_count,
            "created_at": record.created_at,
        }

    @staticmethod
    def _dict_to_record(data: dict) -> SourceRecord:
        """字典转 SourceRecord."""
        return SourceRecord(
            id=data["id"],
            filename=data["filename"],
            file_path=data["file_path"],
            file_size=data["file_size"],
            content_type=data.get("content_type", "application/octet-stream"),
            extract_status=data.get("extract_status", "pending"),
            ingest_status=data.get("ingest_status", "pending"),
            extracted_text_path=data.get("extracted_text_path"),
            page_count=data.get("page_count"),
            created_at=data.get("created_at", datetime.now(timezone.utc).isoformat()),
        )

    # ------------------------------------------------------------------ #
    #  影响分析
    # ------------------------------------------------------------------ #

    def _analyze_impact(self, paths: object, source_id: str) -> ImpactReport:
        """分析删除 source 对 wiki 页面的影响.

        扫描所有 pages/*.md 的 frontmatter，检查 source_refs 字段.

        Args:
            paths: WikiPaths 对象.
            source_id: 要删除的 source ID.

        Returns:
            ImpactReport: 影响报告.
        """
        pages_to_delete: list[str] = []
        pages_to_update: list[str] = []
        orphaned_pages: list[str] = []

        pages_dir = paths.pages_dir
        if not pages_dir.exists():
            return ImpactReport(
                source_id=source_id,
                pages_to_delete=[],
                pages_to_update=[],
                orphaned_pages=[],
            )

        # 扫描所有 markdown 文件
        for md_file in pages_dir.rglob("*.md"):
            relative_path = md_file.relative_to(pages_dir).as_posix()
            try:
                content = md_file.read_text(encoding="utf-8")
                frontmatter = self._extract_frontmatter(content)
                source_refs = frontmatter.get("sources", []) or []
                if isinstance(source_refs, str):
                    source_refs = [source_refs]

                if source_id in source_refs:
                    if len(source_refs) == 1:
                        # 仅依赖此 source，建议删除
                        pages_to_delete.append(relative_path)
                    else:
                        # 还依赖其他 source，建议修订
                        pages_to_update.append(relative_path)
            except Exception:
                continue

        # 识别孤立页面：删除后可能变为孤立的页面
        # 这里简单处理：pages_to_delete 中的页面如果无入链，则标记为孤立
        # 更复杂的分析需要链接图信息，这里仅做基础判断
        for page_path in pages_to_delete:
            # 检查是否有内部链接指向此页面
            has_incoming = False
            for md_file in pages_dir.rglob("*.md"):
                if md_file.name == Path(page_path).name:
                    continue
                try:
                    content = md_file.read_text(encoding="utf-8")
                    # 简单检查是否包含指向该页面的链接
                    link_patterns = [
                        f"[[{page_path}]]",
                        f"[[{page_path}|",
                    ]
                    if any(p in content for p in link_patterns):
                        has_incoming = True
                        break
                except Exception:
                    continue
            if not has_incoming:
                orphaned_pages.append(page_path)

        return ImpactReport(
            source_id=source_id,
            pages_to_delete=pages_to_delete,
            pages_to_update=pages_to_update,
            orphaned_pages=orphaned_pages,
        )

    @staticmethod
    def _extract_frontmatter(content: str) -> dict:
        """从 markdown 内容中提取 frontmatter.

        返回 frontmatter 字典，解析失败返回空字典.
        """
        if content.startswith("---"):
            parts = content.split("---", 2)
            if len(parts) >= 3:
                try:
                    return yaml.safe_load(parts[1]) or {}
                except Exception:
                    pass
        return {}
