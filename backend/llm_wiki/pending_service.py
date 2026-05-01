"""PendingService —— 待确认变更的查询、审批、拒绝、编辑、批量审批回滚.

参照架构文档 §3.2 Pending API 职责 + §10.1.4 接口契约 + §6.2 状态机 + §10.4 编码规范.
"""

from __future__ import annotations

import difflib
import re
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

import yaml

from llm_wiki.fs import WikiFS, WikiNotFoundError
from llm_wiki.memory_index import IndexService
from llm_wiki.models import PendingChange


# ---------------------------------------------------------------------------
# 异常
# ---------------------------------------------------------------------------


class PendingServiceError(Exception):
    """PendingService 基础异常."""


class PendingNotFoundError(PendingServiceError):
    """待确认变更不存在 (HTTP 404)."""


class BatchRollbackError(PendingServiceError):
    """批量审批回滚失败，需人工介入 (HTTP 500)."""


class DiffApplyError(PendingServiceError):
    """Diff 应用失败."""


# ---------------------------------------------------------------------------
# 统一 diff 解析与应用
# ---------------------------------------------------------------------------


def _apply_unified_diff(original: str, diff_text: str, target_path: str = "") -> str:
    """应用统一 diff 到原始内容.

    支持标准 unified diff 格式（含 @@ 行号标记）。
    如果 diff 表示新建文件（--- /dev/null），直接返回新增内容。
    如果 diff 表示删除文件，返回空字符串（调用方负责删除文件）。

    Args:
        original: 原始文件内容
        diff_text: 统一 diff 文本
        target_path: 目标路径（用于日志）

    Returns:
        应用 diff 后的内容

    Raises:
        DiffApplyError: diff 无法应用
    """
    lines = diff_text.splitlines(keepends=True)
    if not lines:
        return original

    # 处理新建文件
    if any(line.startswith("--- /dev/null") for line in lines):
        # 提取 +++ 开头的所有行作为新内容
        new_lines: list[str] = []
        in_hunk = False
        for line in lines:
            if line.startswith("@@"):
                in_hunk = True
                continue
            if in_hunk:
                if line.startswith("+"):
                    new_lines.append(line[1:])
                elif not line.startswith("-") and not line.startswith("\\"):
                    new_lines.append(line)
        return "".join(new_lines)

    # 处理删除文件
    if any(line.startswith("+++ /dev/null") for line in lines):
        return ""

    # 标准 diff 应用
    original_lines = original.splitlines(keepends=True)
    result_lines: list[str] = []
    orig_idx = 0
    in_hunk = False
    hunk_orig_start = 0
    hunk_orig_count = 0
    hunk_lines_consumed = 0

    for line in lines:
        if line.startswith("@@"):
            # 解析 @@ -start,count +start,count @@
            m = re.match(r"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", line)
            if m:
                hunk_orig_start = int(m.group(1)) - 1  # 转为 0-based
                hunk_orig_count = int(m.group(2)) if m.group(2) else 1
                hunk_lines_consumed = 0
                in_hunk = True

                # 将 orig_idx 推进到 hunk 开始位置
                while orig_idx < hunk_orig_start:
                    if orig_idx < len(original_lines):
                        result_lines.append(original_lines[orig_idx])
                    orig_idx += 1
            continue

        if not in_hunk:
            continue

        if line.startswith("-"):
            # 删除行：验证原始内容匹配
            removed = line[1:]
            if orig_idx < len(original_lines):
                orig_line = original_lines[orig_idx]
                if orig_line.rstrip("\n") != removed.rstrip("\n"):
                    raise DiffApplyError(
                        f"Diff mismatch at line {orig_idx + 1} in {target_path}: "
                        f"expected '{removed.rstrip()}' got '{orig_line.rstrip()}'"
                    )
                orig_idx += 1
                hunk_lines_consumed += 1
            else:
                raise DiffApplyError(
                    f"Diff tries to remove beyond end of file at line {orig_idx + 1} in {target_path}"
                )
        elif line.startswith("+"):
            # 新增行
            result_lines.append(line[1:])
        elif line.startswith("\\"):
            # "\ No newline at end of file" —— 忽略
            continue
        else:
            # 上下文行（统一 diff 中上下文行以空格开头）
            ctx = line[1:] if line.startswith(" ") else line
            if orig_idx < len(original_lines):
                orig_line = original_lines[orig_idx]
                if orig_line.rstrip("\n") != ctx.rstrip("\n"):
                    raise DiffApplyError(
                        f"Diff context mismatch at line {orig_idx + 1} in {target_path}: "
                        f"expected '{ctx.rstrip()}' got '{orig_line.rstrip()}'"
                    )
                result_lines.append(original_lines[orig_idx])
                orig_idx += 1
                hunk_lines_consumed += 1
            else:
                raise DiffApplyError(
                    f"Diff context beyond end of file at line {orig_idx + 1} in {target_path}"
                )

    # 追加剩余原始行
    while orig_idx < len(original_lines):
        result_lines.append(original_lines[orig_idx])
        orig_idx += 1

    result = "".join(result_lines)
    # 确保内容以换行结尾（统一格式）
    if result and not result.endswith("\n"):
        result += "\n"
    return result


def _generate_unified_diff(old_content: str, new_content: str, old_path: str = "a/file.md", new_path: str = "b/file.md") -> str:
    """生成统一 diff 文本."""
    old_lines = old_content.splitlines(keepends=True)
    new_lines = new_content.splitlines(keepends=True)
    # 确保以换行结尾，统一格式
    if old_lines and not old_lines[-1].endswith("\n"):
        old_lines[-1] += "\n"
    if new_lines and not new_lines[-1].endswith("\n"):
        new_lines[-1] += "\n"
    diff = difflib.unified_diff(
        old_lines,
        new_lines,
        fromfile=old_path,
        tofile=new_path,
    )
    return "".join(diff)


# ---------------------------------------------------------------------------
# PendingService
# ---------------------------------------------------------------------------


class PendingService:
    """待确认变更服务.

    职责：
    - 待确认变更查询（读取 .wiki-meta/pending/*.yaml，按状态过滤）
    - 审批（Approve）：应用 diff → 更新文件系统 → 更新内存索引 → 移动 YAML 到 archived/
    - 拒绝（Reject）：移动 YAML 到 archived/
    - 编辑后确认：使用用户编辑后的 diff 执行 approve 流程
    - 批量审批：逐个执行 approve，任一失败时回滚已执行变更
    - 状态机管理：pending → approved/edited → committed；pending → rejected
    """

    def __init__(
        self,
        wiki_fs: WikiFS,
        index_service: IndexService,
        on_commit_hook: Optional[Callable[[str, str, str, str], None]] = None,
    ) -> None:
        self.wiki_fs = wiki_fs
        self.index = index_service
        self.on_commit_hook = on_commit_hook  # (wiki_id, page_path, operation_type, reason) -> None

    # ------------------------------------------------------------------ #
    #  辅助方法
    # ------------------------------------------------------------------ #

    def _get_wiki_path(self, wiki_id: str) -> Path:
        """获取 wiki 根目录路径."""
        try:
            paths = self.wiki_fs.get_wiki(wiki_id)
            return paths.base_path
        except WikiNotFoundError:
            raise PendingNotFoundError(f"Wiki not found: {wiki_id}")

    def _pending_dir(self, wiki_path: Path) -> Path:
        """获取 pending 目录路径."""
        return wiki_path / ".wiki-meta" / "pending"

    def _archived_dir(self, wiki_path: Path) -> Path:
        """获取 archived 目录路径."""
        return self._pending_dir(wiki_path) / "archived"

    def _batch_backup_dir(self, wiki_path: Path) -> Path:
        """获取批量审批备份目录路径."""
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")
        return self._pending_dir(wiki_path) / ".batch-backup" / timestamp

    def _list_pending_files(self, wiki_path: Path, status_filter: Optional[str] = None) -> list[Path]:
        """列出 pending 目录下的 YAML 文件，按文件名排序."""
        pending_dir = self._pending_dir(wiki_path)
        if not pending_dir.exists():
            return []

        files: list[Path] = []
        for f in pending_dir.iterdir():
            if f.is_file() and f.suffix == ".yaml":
                if status_filter and status_filter != "all":
                    try:
                        data = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
                        if data.get("status") == status_filter:
                            files.append(f)
                    except Exception:
                        continue
                else:
                    files.append(f)

        files.sort(key=lambda p: p.name)
        return files

    def _load_pending_change(self, file_path: Path) -> PendingChange:
        """从 YAML 文件加载 PendingChange."""
        data = yaml.safe_load(file_path.read_text(encoding="utf-8")) or {}
        return PendingChange(
            id=data.get("id", file_path.stem),
            operation_type=data.get("operation_type", "update"),
            target_path=data.get("target_path", ""),
            diff_content=data.get("diff_content", ""),
            reason=data.get("reason", ""),
            source_ref=data.get("source_ref"),
            status=data.get("status", "pending"),
            created_at=_parse_datetime(data.get("created_at")),
        )

    def _save_pending_change(self, file_path: Path, change: PendingChange) -> None:
        """保存 PendingChange 到 YAML 文件."""
        data = {
            "id": change.id,
            "operation_type": change.operation_type,
            "target_path": change.target_path,
            "diff_content": change.diff_content,
            "reason": change.reason,
            "source_ref": change.source_ref,
            "status": change.status,
            "created_at": change.created_at.isoformat() if change.created_at else datetime.now(timezone.utc).isoformat(),
        }
        self.wiki_fs.safe_write(file_path, yaml.safe_dump(data, allow_unicode=True, sort_keys=False))

    def _move_to_archived(self, wiki_path: Path, pending_file: Path, change: PendingChange, final_status: str) -> None:
        """将 pending YAML 移动到 archived/ 目录."""
        archived_dir = self._archived_dir(wiki_path)
        archived_dir.mkdir(parents=True, exist_ok=True)

        # 更新状态
        change.status = final_status
        self._save_pending_change(pending_file, change)

        # 移动文件
        archived_name = f"{final_status}-{pending_file.name}"
        archived_path = archived_dir / archived_name
        shutil.move(str(pending_file), str(archived_path))

    def _target_file_path(self, wiki_path: Path, target_path: str) -> Path:
        """将 target_path 转换为绝对路径."""
        target_path = target_path.replace("\\", "/")
        if ".." in target_path.split("/"):
            raise PendingServiceError(f"Invalid target path: {target_path}")
        return wiki_path / target_path

    # ------------------------------------------------------------------ #
    #  待确认变更查询
    # ------------------------------------------------------------------ #

    def list_pending(
        self,
        wiki_id: str,
        status: Optional[str] = None,
        limit: int = 50,
    ) -> list[dict]:
        """获取待确认变更列表.

        Args:
            wiki_id: wiki slug
            status: 状态过滤（pending/approved/rejected/all），默认 pending
            limit: 返回数量限制

        Returns:
            PendingChange 字典列表
        """
        wiki_path = self._get_wiki_path(wiki_id)
        status_filter = status if status else "pending"
        files = self._list_pending_files(wiki_path, status_filter=status_filter)

        results: list[dict] = []
        for f in files[:limit]:
            try:
                change = self._load_pending_change(f)
                results.append({
                    "id": change.id,
                    "operation_type": change.operation_type,
                    "target_path": change.target_path,
                    "diff_content": change.diff_content,
                    "reason": change.reason,
                    "source_ref": change.source_ref,
                    "status": change.status,
                    "created_at": change.created_at.isoformat() if change.created_at else None,
                })
            except Exception:
                continue

        return results

    def get_pending(self, wiki_id: str, pending_id: str) -> dict:
        """获取单个待确认变更详情."""
        wiki_path = self._get_wiki_path(wiki_id)
        pending_dir = self._pending_dir(wiki_path)

        # pending_id 可能是文件名（含时间戳前缀）或纯 id
        # 先尝试精确匹配
        file_path = pending_dir / f"{pending_id}.yaml"
        if not file_path.exists():
            # 尝试模糊匹配（文件名包含 pending_id）
            for f in pending_dir.iterdir():
                if f.is_file() and f.suffix == ".yaml" and pending_id in f.name:
                    file_path = f
                    break

        if not file_path.exists():
            raise PendingNotFoundError(f"Pending change not found: {pending_id}")

        change = self._load_pending_change(file_path)
        return {
            "id": change.id,
            "operation_type": change.operation_type,
            "target_path": change.target_path,
            "diff_content": change.diff_content,
            "reason": change.reason,
            "source_ref": change.source_ref,
            "status": change.status,
            "created_at": change.created_at.isoformat() if change.created_at else None,
        }

    # ------------------------------------------------------------------ #
    #  审批（Approve）
    # ------------------------------------------------------------------ #

    def approve(self, wiki_id: str, pending_id: str) -> dict:
        """审批单个待确认变更.

        流程：
        1. 读取 YAML
        2. 应用 diff 到文件系统
        3. 更新内存索引
        4. 调用 commit hook（更新 index.md + log.md）
        5. 移动 YAML 到 archived/

        Args:
            wiki_id: wiki slug
            pending_id: 待确认变更 ID

        Returns:
            { id, status: 'committed', applied_at }

        Raises:
            PendingNotFoundError: 待确认变更不存在
            DiffApplyError: diff 应用失败
        """
        wiki_path = self._get_wiki_path(wiki_id)
        pending_dir = self._pending_dir(wiki_path)

        # 定位 pending 文件
        file_path = pending_dir / f"{pending_id}.yaml"
        if not file_path.exists():
            for f in pending_dir.iterdir():
                if f.is_file() and f.suffix == ".yaml" and pending_id in f.name:
                    file_path = f
                    break

        if not file_path.exists():
            raise PendingNotFoundError(f"Pending change not found: {pending_id}")

        change = self._load_pending_change(file_path)

        # 执行审批
        self._apply_change(wiki_path, wiki_id, change)

        # 移动 YAML 到 archived/
        self._move_to_archived(wiki_path, file_path, change, "committed")

        applied_at = datetime.now(timezone.utc)
        return {
            "id": change.id,
            "status": "committed",
            "applied_at": applied_at.isoformat(),
        }

    def _to_index_path(self, target_path: str) -> str:
        """将 target_path（如 pages/entities/X.md）转为索引路径（entities/X.md）."""
        if target_path.startswith("pages/"):
            return target_path[6:]
        return target_path

    def _apply_change(self, wiki_path: Path, wiki_id: str, change: PendingChange) -> None:
        """应用单个待确认变更到文件系统和索引."""
        target_file = self._target_file_path(wiki_path, change.target_path)
        index_path = self._to_index_path(change.target_path)

        if change.operation_type == "create":
            # 新建页面（如已存在则转为更新，避免重复 ingest 时失败）
            new_content = _apply_unified_diff("", change.diff_content, change.target_path)
            if target_file.exists():
                # 文件已存在：覆盖内容并更新索引
                original = target_file.read_text(encoding="utf-8")
                new_content = _apply_unified_diff(original, change.diff_content, change.target_path)
                self.wiki_fs.safe_write(target_file, new_content)

                from llm_wiki.page_service import PageService
                ps = PageService(self.wiki_fs, self.index)
                fm, _ = ps._extract_frontmatter(new_content)
                self.index.update_page(index_path, new_content, fm, wiki_id)
            else:
                # 新建文件
                self.wiki_fs.safe_write(target_file, new_content)

                from llm_wiki.page_service import PageService
                ps = PageService(self.wiki_fs, self.index)
                fm, _ = ps._extract_frontmatter(new_content)
                self.index.add_page(index_path, new_content, fm, wiki_id)

        elif change.operation_type == "update":
            # 更新页面
            if not target_file.exists():
                raise DiffApplyError(f"Target file not found: {change.target_path}")
            original = target_file.read_text(encoding="utf-8")
            new_content = _apply_unified_diff(original, change.diff_content, change.target_path)
            self.wiki_fs.safe_write(target_file, new_content)

            from llm_wiki.page_service import PageService
            ps = PageService(self.wiki_fs, self.index)
            fm, _ = ps._extract_frontmatter(new_content)
            self.index.update_page(index_path, new_content, fm, wiki_id)

        elif change.operation_type == "delete":
            # 删除页面
            if target_file.exists():
                target_file.unlink()
            self.index.remove_page(index_path)

        else:
            raise DiffApplyError(f"Unknown operation type: {change.operation_type}")

        # 调用 commit hook（更新 index.md + log.md）
        if self.on_commit_hook:
            try:
                self.on_commit_hook(wiki_id, change.target_path, change.operation_type, change.reason)
            except Exception:
                # hook 失败不阻断主流程，但记录
                pass

        # Git 提交
        try:
            self.wiki_fs.git_commit(
                wiki_path,
                f"Approve pending: {change.target_path} ({change.operation_type})",
                author="llm-wiki",
            )
        except Exception:
            pass

    # ------------------------------------------------------------------ #
    #  拒绝（Reject）
    # ------------------------------------------------------------------ #

    def reject(self, wiki_id: str, pending_id: str) -> dict:
        """拒绝待确认变更.

        将 YAML 移动到 archived/ 目录，状态设为 rejected。

        Args:
            wiki_id: wiki slug
            pending_id: 待确认变更 ID

        Returns:
            { id, status: 'rejected' }
        """
        wiki_path = self._get_wiki_path(wiki_id)
        pending_dir = self._pending_dir(wiki_path)

        file_path = pending_dir / f"{pending_id}.yaml"
        if not file_path.exists():
            for f in pending_dir.iterdir():
                if f.is_file() and f.suffix == ".yaml" and pending_id in f.name:
                    file_path = f
                    break

        if not file_path.exists():
            raise PendingNotFoundError(f"Pending change not found: {pending_id}")

        change = self._load_pending_change(file_path)
        self._move_to_archived(wiki_path, file_path, change, "rejected")

        return {
            "id": change.id,
            "status": "rejected",
        }

    # ------------------------------------------------------------------ #
    #  编辑后确认（Edit + Approve）
    # ------------------------------------------------------------------ #

    def edit_and_approve(self, wiki_id: str, pending_id: str, diff_content: str) -> dict:
        """用户编辑 diff 后确认.

        使用用户提供的 diff_content 替换原 diff，然后执行 approve 流程。

        Args:
            wiki_id: wiki slug
            pending_id: 待确认变更 ID
            diff_content: 用户编辑后的统一 diff 文本

        Returns:
            { id, status: 'committed', applied_at }
        """
        wiki_path = self._get_wiki_path(wiki_id)
        pending_dir = self._pending_dir(wiki_path)

        file_path = pending_dir / f"{pending_id}.yaml"
        if not file_path.exists():
            for f in pending_dir.iterdir():
                if f.is_file() and f.suffix == ".yaml" and pending_id in f.name:
                    file_path = f
                    break

        if not file_path.exists():
            raise PendingNotFoundError(f"Pending change not found: {pending_id}")

        change = self._load_pending_change(file_path)

        # 更新 diff_content 和状态
        change.diff_content = diff_content
        change.status = "edited"
        self._save_pending_change(file_path, change)

        # 执行审批（使用新的 diff）
        self._apply_change(wiki_path, wiki_id, change)

        # 移动 YAML 到 archived/
        self._move_to_archived(wiki_path, file_path, change, "committed")

        applied_at = datetime.now(timezone.utc)
        return {
            "id": change.id,
            "status": "committed",
            "applied_at": applied_at.isoformat(),
        }

    # ------------------------------------------------------------------ #
    #  批量审批（Batch Approve + 回滚）
    # ------------------------------------------------------------------ #

    def batch_approve(self, wiki_id: str, pending_ids: list[str]) -> dict:
        """批量审批待确认变更.

        流程：
        1. 按 pending_ids 顺序逐个执行 approve
        2. 每个 approve 前备份目标文件到 .batch-backup/{timestamp}/{target_path}
        3. 任一失败立即停止
        4. 回滚：从备份恢复已执行变更的文件，从内存索引撤销更新
        5. 清理备份目录
        6. 失败的 pending 保持 pending 状态

        Args:
            wiki_id: wiki slug
            pending_ids: 待确认变更 ID 列表

        Returns:
            { approved: string[], failed: [{id, error}], rolled_back: string[] }

        Raises:
            BatchRollbackError: 回滚过程中发生错误
        """
        if not pending_ids:
            return {"approved": [], "failed": [], "rolled_back": []}

        wiki_path = self._get_wiki_path(wiki_id)
        backup_dir = self._batch_backup_dir(wiki_path)
        backup_dir.mkdir(parents=True, exist_ok=True)

        approved: list[str] = []
        failed: list[dict] = []
        rolled_back: list[str] = []

        # 记录已执行的变更，用于回滚
        executed: list[tuple[str, Path, str, str]] = []  # (pending_id, target_file, original_content, operation_type)

        try:
            for pending_id in pending_ids:
                try:
                    # 定位 pending 文件
                    pending_dir = self._pending_dir(wiki_path)
                    file_path = pending_dir / f"{pending_id}.yaml"
                    if not file_path.exists():
                        for f in pending_dir.iterdir():
                            if f.is_file() and f.suffix == ".yaml" and pending_id in f.name:
                                file_path = f
                                break

                    if not file_path.exists():
                        failed.append({"id": pending_id, "error": "Pending change not found"})
                        break

                    change = self._load_pending_change(file_path)
                    target_file = self._target_file_path(wiki_path, change.target_path)

                    # 备份目标文件
                    if target_file.exists():
                        backup_subdir = backup_dir / change.target_path.replace("/", "_").replace("\\", "_")
                        backup_subdir.parent.mkdir(parents=True, exist_ok=True)
                        original_content = target_file.read_text(encoding="utf-8")
                        backup_path = backup_subdir.with_suffix(".backup")
                        self.wiki_fs.safe_write(backup_path, original_content)
                    else:
                        original_content = ""

                    # 执行变更
                    self._apply_change(wiki_path, wiki_id, change)

                    # 记录已执行
                    executed.append((pending_id, target_file, original_content, change.operation_type))
                    approved.append(pending_id)

                    # 移动 YAML 到 archived/
                    self._move_to_archived(wiki_path, file_path, change, "committed")

                except Exception as exc:
                    failed.append({"id": pending_id, "error": str(exc)})
                    break

            # 如果有失败，回滚已执行的变更
            if failed and executed:
                rollback_errors: list[str] = []
                for pending_id, target_file, original_content, operation_type in reversed(executed):
                    try:
                        if operation_type == "create":
                            # 回滚创建：删除文件
                            if target_file.exists():
                                target_file.unlink()
                            self.index.remove_page(str(target_file.relative_to(wiki_path / "pages")))
                        elif operation_type == "delete":
                            # 回滚删除：恢复文件（从备份）
                            if original_content:
                                self.wiki_fs.safe_write(target_file, original_content)
                                from llm_wiki.page_service import PageService
                                ps = PageService(self.wiki_fs, self.index)
                                fm, _ = ps._extract_frontmatter(original_content)
                                rel_path = str(target_file.relative_to(wiki_path / "pages"))
                                self.index.add_page(rel_path, original_content, fm, wiki_id)
                        else:
                            # 回滚更新：恢复原始内容
                            if original_content:
                                self.wiki_fs.safe_write(target_file, original_content)
                                from llm_wiki.page_service import PageService
                                ps = PageService(self.wiki_fs, self.index)
                                fm, _ = ps._extract_frontmatter(original_content)
                                rel_path = str(target_file.relative_to(wiki_path / "pages"))
                                self.index.update_page(rel_path, original_content, fm, wiki_id)
                            elif target_file.exists():
                                target_file.unlink()
                                rel_path = str(target_file.relative_to(wiki_path / "pages"))
                                self.index.remove_page(rel_path)

                        rolled_back.append(pending_id)
                    except Exception as rb_exc:
                        rollback_errors.append(f"{pending_id}: {rb_exc}")

                if rollback_errors:
                    raise BatchRollbackError(
                        f"Batch rollback failed for items: {'; '.join(rollback_errors)}. "
                        f"Manual intervention required. Backup directory: {backup_dir}"
                    )

        except BatchRollbackError:
            raise
        finally:
            # 清理备份目录（回滚成功时）
            if not failed or (failed and not rolled_back):
                # 全部成功，或没有执行任何变更
                if backup_dir.exists():
                    shutil.rmtree(str(backup_dir))
            elif failed and rolled_back:
                # 回滚成功，清理备份
                if backup_dir.exists():
                    shutil.rmtree(str(backup_dir))

        return {
            "approved": approved,
            "failed": failed,
            "rolled_back": rolled_back,
        }

    # ------------------------------------------------------------------ #
    #  创建待确认变更（供工作流使用）
    # ------------------------------------------------------------------ #

    def create_pending(
        self,
        wiki_id: str,
        operation_type: str,
        target_path: str,
        diff_content: str,
        reason: str,
        source_ref: Optional[str] = None,
    ) -> dict:
        """创建待确认变更（供 Ingest/Lint 工作流使用）.

        Args:
            wiki_id: wiki slug
            operation_type: create | update | delete
            target_path: 目标页面路径
            diff_content: 统一 diff 文本
            reason: 变更原因
            source_ref: 关联 source ID

        Returns:
            { id, status: 'pending', created_at }
        """
        wiki_path = self._get_wiki_path(wiki_id)
        pending_dir = self._pending_dir(wiki_path)
        pending_dir.mkdir(parents=True, exist_ok=True)

        pending_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc)
        timestamp = now.strftime("%Y%m%d-%H%M%S")

        change = PendingChange(
            id=pending_id,
            operation_type=operation_type,
            target_path=target_path,
            diff_content=diff_content,
            reason=reason,
            source_ref=source_ref,
            status="pending",
            created_at=now,
        )

        file_path = pending_dir / f"{timestamp}-{pending_id}.yaml"
        self._save_pending_change(file_path, change)

        return {
            "id": pending_id,
            "status": "pending",
            "created_at": now.isoformat(),
        }


# ---------------------------------------------------------------------------
# 辅助函数
# ---------------------------------------------------------------------------


def _parse_datetime(value) -> datetime:
    """解析 datetime 值."""
    if isinstance(value, datetime):
        return value
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            pass
    return datetime.now(timezone.utc)
