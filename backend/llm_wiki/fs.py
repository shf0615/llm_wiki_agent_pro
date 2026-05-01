"""Wiki 文件系统抽象 —— 目录 CRUD、原子写入、路径安全、Git 自动提交封装."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import git
import yaml


@dataclass
class WikiPaths:
    """Wiki 目录路径集合."""

    slug: str
    base_path: Path
    schema_path: Path
    index_path: Path
    log_path: Path
    pages_dir: Path
    sources_dir: Path
    attachments_dir: Path
    meta_dir: Path


class WikiFS:
    """Wiki 文件系统抽象.

    职责：
    - Wiki 目录 CRUD（创建、删除移入 trash、恢复、列表）
    - 文件原子写入（safe_write）
    - 路径安全校验（防止路径遍历）
    - Git 自动提交封装（每个 wiki 目录为独立 git 仓库）
    """

    # 默认 Schema 模板
    DEFAULT_SCHEMA_TEMPLATE = """# Schema

## Page Types
- entity: 描述具体实体（人、组织、技术）
- concept: 描述抽象概念、理论
- synthesis: 综合多个来源的洞察

## Frontmatter Schema
```yaml
type: entity | concept | synthesis
sources: [source-id-1]          # 追溯到具体 source
created: 2026-04-15
updated: 2026-04-20
tags: [tag1, tag2]
status: normal | protected | locked
```

## Naming Conventions
- 实体页: entities/{Entity-Name}.md
- 概念页: concepts/{Concept-Name}.md
- 综合页: syntheses/{Synthesis-Title}.md

## Ingest Prompt
请分析以下 source 文本，确定需要创建或更新的 wiki 页面。
对每个页面，说明：
1. 页面类型（entity/concept/synthesis）
2. 页面标题（遵循命名约定）
3. 内容大纲
4. 与其他页面的关联

## Query Prompt
请基于以下 wiki 页面内容回答用户问题。
要求：
1. 引用具体的 wiki 页面作为来源
2. 如果 wiki 中没有相关内容，明确告知用户
3. 综合多个页面时，注意消除矛盾

## Lint Prompt
请检查以下 wiki 页面，识别：
1. 矛盾声明（同一实体在不同页面中的不一致描述）
2. 过时信息（与最新 source 冲突的内容）
3. 孤立页面（无入链也无出链的页面）
4. 缺失交叉引用（页面中提到但未创建链接的概念）
对每个问题，给出具体位置和修复建议。
"""

    # 研究模板 Schema
    RESEARCH_SCHEMA_TEMPLATE = """# Schema

## Page Types
- entity: 描述具体实体（人、组织、技术、论文）
- concept: 描述抽象概念、理论、方法
- synthesis: 综合多个来源的洞察
- paper_review: 单篇论文的深度解读

## Frontmatter Schema
```yaml
type: entity | concept | synthesis | paper_review
sources: [source-id-1]
created: 2026-04-15
updated: 2026-04-20
tags: [tag1, tag2]
status: normal | protected | locked
```

## Naming Conventions
- 实体页: entities/{Entity-Name}.md
- 概念页: concepts/{Concept-Name}.md
- 综合页: syntheses/{Synthesis-Title}.md
- 论文解读: paper-reviews/{Paper-Title}.md

## Ingest Prompt
作为学术研究助手，请分析以下 source（论文/文献），确定需要创建或更新的 wiki 页面。
特别关注：
1. 论文中提出的新方法/技术 → entity 或 concept 页
2. 论文的核心贡献 → synthesis 页
3. 论文本身的深度解读 → paper_review 页
4. 与已有页面的关联和对比

## Query Prompt
请基于 wiki 中的研究笔记回答学术问题。
要求：
1. 引用具体的论文和 wiki 页面
2. 对比不同论文的观点时，注意方法论差异
3. 如果 wiki 中信息不足，明确说明

## Lint Prompt
请检查研究 wiki 的健康状况：
1. 矛盾声明（同一技术在不同论文中的不同描述）
2. 过时研究（被后续论文推翻的结论）
3. 孤立论文（未被其他页面引用的 paper_review）
4. 缺失的方法论对比
"""

    _SCHEMA_TEMPLATES: dict[str, str] = {
        "default": DEFAULT_SCHEMA_TEMPLATE,
        "research": RESEARCH_SCHEMA_TEMPLATE,
        "empty": "",
    }

    def __init__(self, data_dir: Path) -> None:
        self.data_dir = Path(data_dir)
        self.wikis_dir = self.data_dir / "wikis"
        self.trash_dir = self.data_dir / "trash"
        self._ensure_dirs()

    def _ensure_dirs(self) -> None:
        """确保基础目录存在."""
        self.wikis_dir.mkdir(parents=True, exist_ok=True)
        self.trash_dir.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------ #
    #  Slug 生成
    # ------------------------------------------------------------------ #
    @staticmethod
    def slugify(name: str) -> str:
        """将 wiki 名称转换为 URL-safe slug.

        规则：
        - 小写
        - 非字母数字非CJK字符替换为 '-'
        - 首尾去 '-'
        - 最大 50 字符
        """
        slug = name.lower()
        # 保留 a-z, 0-9, CJK 统一表意文字（一-鿿）
        slug = re.sub(r"[^a-z0-9一-鿿]+", "-", slug)
        slug = slug.strip("-")
        return slug[:50]

    def _ensure_unique_slug(self, slug: str) -> str:
        """确保 slug 在 wikis/ 和 trash/ 中唯一."""
        base_slug = slug
        counter = 1
        while (self.wikis_dir / slug).exists() or (self.trash_dir / slug).exists():
            suffix = f"-{counter}"
            slug = base_slug[: 50 - len(suffix)] + suffix
            counter += 1
        return slug

    # ------------------------------------------------------------------ #
    #  Wiki 目录 CRUD
    # ------------------------------------------------------------------ #
    def create_wiki(self, name: str, template: str = "default") -> WikiPaths:
        """创建 wiki 目录结构，返回路径信息.

        目录结构：
            {slug}/
                schema.md
                index.md
                log.md
                pages/
                sources/
                attachments/
                .wiki-meta/
                    pending/
                    archived/
                    extracted/
        """
        slug = self._ensure_unique_slug(self.slugify(name))
        wiki_path = self.wikis_dir / slug
        wiki_path.mkdir(parents=True, exist_ok=False)

        # 子目录
        pages_dir = wiki_path / "pages"
        sources_dir = wiki_path / "sources"
        attachments_dir = wiki_path / "attachments"
        meta_dir = wiki_path / ".wiki-meta"
        pending_dir = meta_dir / "pending"
        archived_dir = pending_dir / "archived"
        extracted_dir = meta_dir / "extracted"

        for d in (pages_dir, sources_dir, attachments_dir, meta_dir,
                  pending_dir, archived_dir, extracted_dir):
            d.mkdir(parents=True, exist_ok=True)

        # 初始化文件
        schema_path = wiki_path / "schema.md"
        index_path = wiki_path / "index.md"
        log_path = wiki_path / "log.md"

        schema_content = self._SCHEMA_TEMPLATES.get(template, self.DEFAULT_SCHEMA_TEMPLATE)
        self.safe_write(schema_path, schema_content)

        now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        self.safe_write(
            index_path,
            f"# {name}\n\n> Wiki 内容目录，由系统自动维护。\n\n"
        )
        self.safe_write(
            log_path,
            f"# Log\n\n> 操作日志，按时间顺序追加。\n\n"
            f"- [{now}] Wiki created: {name} (template: {template})\n"
        )

        # 初始化 git 仓库
        self._init_git_repo(wiki_path)
        self.git_commit(wiki_path, f"Initialize wiki: {name}", author="llm-wiki")

        return WikiPaths(
            slug=slug,
            base_path=wiki_path,
            schema_path=schema_path,
            index_path=index_path,
            log_path=log_path,
            pages_dir=pages_dir,
            sources_dir=sources_dir,
            attachments_dir=attachments_dir,
            meta_dir=meta_dir,
        )

    def delete_wiki(self, slug: str) -> Path:
        """将 wiki 移入 trash/，保留 30 天.

        返回 trash 中的路径.
        """
        paths = self.get_wiki(slug)
        wiki_path = paths.base_path
        slug = paths.slug

        # 验证路径在 wikis_dir 内
        self.validate_path(wiki_path, self.wikis_dir)

        timestamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        trash_name = f"{slug}-{timestamp}"
        trash_path = self.trash_dir / trash_name

        shutil.move(str(wiki_path), str(trash_path))
        return trash_path

    def recover_wiki(self, trash_path: Path) -> WikiPaths:
        """从 trash/ 恢复 wiki.

        trash_path 为 delete_wiki 返回的完整路径.
        """
        trash_path = Path(trash_path)
        self.validate_path(trash_path, self.trash_dir)

        if not trash_path.exists():
            raise WikiNotFoundError(f"Trash entry not found: {trash_path}")

        # 从 trash 路径中提取原始 slug（去掉尾部时间戳）
        trash_name = trash_path.name
        # 格式: {slug}-{YYYYMMDD}-{HHMMSS}
        # 使用正则匹配尾部的时间戳：8位日期-6位时间
        import re as _re
        m = _re.search(r'-(\d{8})-(\d{6})$', trash_name)
        if m:
            slug = trash_name[:m.start()]
        else:
            slug = trash_name

        # 确保恢复后的 slug 唯一
        slug = self._ensure_unique_slug(slug)
        wiki_path = self.wikis_dir / slug

        shutil.move(str(trash_path), str(wiki_path))

        return WikiPaths(
            slug=slug,
            base_path=wiki_path,
            schema_path=wiki_path / "schema.md",
            index_path=wiki_path / "index.md",
            log_path=wiki_path / "log.md",
            pages_dir=wiki_path / "pages",
            sources_dir=wiki_path / "sources",
            attachments_dir=wiki_path / "attachments",
            meta_dir=wiki_path / ".wiki-meta",
        )

    def list_wikis(self) -> list[WikiPaths]:
        """列出所有 wiki."""
        results: list[WikiPaths] = []
        if not self.wikis_dir.exists():
            return results

        for entry in sorted(self.wikis_dir.iterdir()):
            if entry.is_dir():
                slug = entry.name
                results.append(
                    WikiPaths(
                        slug=slug,
                        base_path=entry,
                        schema_path=entry / "schema.md",
                        index_path=entry / "index.md",
                        log_path=entry / "log.md",
                        pages_dir=entry / "pages",
                        sources_dir=entry / "sources",
                        attachments_dir=entry / "attachments",
                        meta_dir=entry / ".wiki-meta",
                    )
                )
        return results

    def get_wiki(self, slug: str) -> WikiPaths:
        """获取指定 wiki 的路径信息.

        支持 slug 或 UUID 查找。先按 slug 匹配目录名，
        失败则扫描所有 wiki 的 wiki-info.yaml 匹配 id。
        """
        wiki_path = self.wikis_dir / slug
        if wiki_path.exists():
            return WikiPaths(
                slug=slug,
                base_path=wiki_path,
                schema_path=wiki_path / "schema.md",
                index_path=wiki_path / "index.md",
                log_path=wiki_path / "log.md",
                pages_dir=wiki_path / "pages",
                sources_dir=wiki_path / "sources",
                attachments_dir=wiki_path / "attachments",
                meta_dir=wiki_path / ".wiki-meta",
            )

        # 按 UUID 查找
        for candidate in self.wikis_dir.iterdir():
            if not candidate.is_dir():
                continue
            info_file = candidate / ".wiki-meta" / "wiki-info.yaml"
            if info_file.exists():
                try:
                    data = yaml.safe_load(info_file.read_text(encoding="utf-8")) or {}
                    if data.get("id") == slug:
                        found_slug = data.get("slug", candidate.name)
                        return WikiPaths(
                            slug=found_slug,
                            base_path=candidate,
                            schema_path=candidate / "schema.md",
                            index_path=candidate / "index.md",
                            log_path=candidate / "log.md",
                            pages_dir=candidate / "pages",
                            sources_dir=candidate / "sources",
                            attachments_dir=candidate / "attachments",
                            meta_dir=candidate / ".wiki-meta",
                        )
                except Exception:
                    continue

        raise WikiNotFoundError(f"Wiki not found: {slug}")

    # ------------------------------------------------------------------ #
    #  文件原子写入 / 安全读取
    # ------------------------------------------------------------------ #
    def safe_write(self, path: Path, content: str) -> None:
        """原子写入文件：先写临时文件，成功后 os.replace 重命名."""
        path = Path(path)
        # 确保父目录存在
        path.parent.mkdir(parents=True, exist_ok=True)

        temp_path = path.with_suffix(path.suffix + ".tmp")
        try:
            temp_path.write_text(content, encoding="utf-8")
            os.replace(str(temp_path), str(path))
        except Exception:
            # 清理临时文件
            if temp_path.exists():
                temp_path.unlink()
            raise

    def safe_read(self, path: Path) -> str:
        """安全读取文件内容."""
        path = Path(path)
        if not path.exists():
            raise FileNotFoundError(f"File not found: {path}")
        return path.read_text(encoding="utf-8")

    # ------------------------------------------------------------------ #
    #  路径安全校验
    # ------------------------------------------------------------------ #
    def validate_path(self, path: Path, base: Path) -> Path:
        """验证 path 在 base 目录内，防止路径遍历攻击.

        规则：
        - 拒绝包含 '..' 的路径组件
        - 解析绝对路径后检查是否在 base 下

        返回：解析后的绝对路径
        """
        path = Path(path).resolve()
        base = Path(base).resolve()

        # 检查路径字符串中是否包含 .. 组件（防御性检查）
        for part in path.parts:
            if part == "..":
                raise PathTraversalError(
                    f"Path traversal detected: {path}"
                )

        # 检查解析后的路径是否在 base 下
        try:
            path.relative_to(base)
        except ValueError as exc:
            raise PathTraversalError(
                f"Path {path} is outside base directory {base}"
            ) from exc

        return path

    # ------------------------------------------------------------------ #
    #  Git 自动提交封装
    # ------------------------------------------------------------------ #
    def _init_git_repo(self, wiki_path: Path) -> None:
        """初始化 wiki 目录为 git 仓库."""
        wiki_path = Path(wiki_path)
        git_dir = wiki_path / ".git"
        if not git_dir.exists():
            git.Repo.init(str(wiki_path))

    def git_commit(self, wiki_path: Path, message: str, author: str = "llm-wiki") -> None:
        """自动 git commit.

        前缀规则：
        - LLM 生成变更: [llm-wiki] {操作类型}: {说明}
        - 用户手动编辑: [user] {说明}
        """
        wiki_path = Path(wiki_path)
        self.validate_path(wiki_path, self.wikis_dir)

        git_dir = wiki_path / ".git"
        if not git_dir.exists():
            self._init_git_repo(wiki_path)

        repo = git.Repo(str(wiki_path))

        # 检查是否有变更
        if not repo.is_dirty(untracked_files=True):
            return

        # 构建提交信息前缀
        if author == "llm-wiki":
            prefix = "[llm-wiki]"
        elif author == "user":
            prefix = "[user]"
        else:
            prefix = f"[{author}]"

        full_message = f"{prefix} {message}"

        # 添加所有变更
        repo.git.add("--all")

        # 配置提交者信息（如果不存在）
        try:
            repo.config_reader().get_value("user", "name")
        except Exception:
            with repo.config_writer() as cfg:
                cfg.set_value("user", "name", "LLM Wiki")
                cfg.set_value("user", "email", "llm-wiki@localhost")

        repo.index.commit(full_message)

    def git_amend_last_commit(self, wiki_path: Path, message: str, author: str = "llm-wiki") -> None:
        """使用 --amend 合并到上一次提交（Git 噪音缓解策略）."""
        wiki_path = Path(wiki_path)
        self.validate_path(wiki_path, self.wikis_dir)

        git_dir = wiki_path / ".git"
        if not git_dir.exists():
            return

        repo = git.Repo(str(wiki_path))
        if not repo.heads:
            # 无提交历史，直接创建新提交
            self.git_commit(wiki_path, message, author)
            return

        if author == "llm-wiki":
            prefix = "[llm-wiki]"
        elif author == "user":
            prefix = "[user]"
        else:
            prefix = f"[{author}]"

        full_message = f"{prefix} {message}"

        repo.git.add("--all")
        repo.git.commit("--amend", "-m", full_message)

    def get_last_commit_message(self, wiki_path: Path) -> Optional[str]:
        """获取最近一次提交信息."""
        wiki_path = Path(wiki_path)
        git_dir = wiki_path / ".git"
        if not git_dir.exists():
            return None

        repo = git.Repo(str(wiki_path))
        if not repo.heads:
            return None

        return repo.head.commit.message

    # ------------------------------------------------------------------ #
    #  辅助方法
    # ------------------------------------------------------------------ #
    def list_trash(self) -> list[Path]:
        """列出 trash/ 中的所有 wiki."""
        if not self.trash_dir.exists():
            return []
        return sorted(p for p in self.trash_dir.iterdir() if p.is_dir())

    def permanently_delete_trash(self, trash_path: Path) -> None:
        """永久删除 trash 中的 wiki（超过 30 天后调用）."""
        trash_path = Path(trash_path)
        self.validate_path(trash_path, self.trash_dir)
        shutil.rmtree(str(trash_path))


# ---------------------------------------------------------------------- #
#  异常
# ---------------------------------------------------------------------- #
class WikiFSError(Exception):
    """WikiFS 基础异常."""


class WikiNotFoundError(WikiFSError):
    """Wiki 不存在."""


class PathTraversalError(WikiFSError):
    """路径遍历攻击检测."""
