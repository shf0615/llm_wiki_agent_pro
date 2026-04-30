"""Schema Loader —— 读取 wiki 目录的 Schema.md，验证格式，解析为结构化规则."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import yaml

from llm_wiki.fs import WikiFS


@dataclass
class SchemaRules:
    """解析后的 Schema 规则."""

    page_types: list[str]              # 允许的页面类型
    frontmatter_schema: dict           # frontmatter 字段定义
    naming_conventions: dict           # 命名约定
    ingest_prompt: str                 # Ingest 工作流 prompt
    query_prompt: str                  # Query 工作流 prompt
    lint_prompt: str                   # Lint 工作流 prompt
    directory_structure: dict          # 目录结构定义


class SchemaLoader:
    """Schema 加载器.

    职责：
    - 读取 wiki 目录的 Schema.md
    - 验证格式（至少包含页面类型定义）
    - 解析为结构化 SchemaRules
    - 解析失败时返回默认 Schema 模板
    """

    # 默认 Schema 规则（解析失败时的降级）
    DEFAULT_RULES = SchemaRules(
        page_types=["entity", "concept", "synthesis"],
        frontmatter_schema={
            "type": {"type": "string", "required": True},
            "sources": {"type": "list", "required": True},
            "created": {"type": "string", "required": True},
            "updated": {"type": "string", "required": False},
            "tags": {"type": "list", "required": False},
            "status": {"type": "string", "required": False, "default": "normal"},
        },
        naming_conventions={
            "entity": "entities/{Entity-Name}.md",
            "concept": "concepts/{Concept-Name}.md",
            "synthesis": "syntheses/{Synthesis-Title}.md",
        },
        ingest_prompt=(
            "请分析以下 source 文本，确定需要创建或更新的 wiki 页面。\n"
            "对每个页面，说明：\n"
            "1. 页面类型（entity/concept/synthesis）\n"
            "2. 页面标题（遵循命名约定）\n"
            "3. 内容大纲\n"
            "4. 与其他页面的关联"
        ),
        query_prompt=(
            "请基于以下 wiki 页面内容回答用户问题。\n"
            "要求：\n"
            "1. 引用具体的 wiki 页面作为来源\n"
            "2. 如果 wiki 中没有相关内容，明确告知用户\n"
            "3. 综合多个页面时，注意消除矛盾"
        ),
        lint_prompt=(
            "请检查以下 wiki 页面，识别：\n"
            "1. 矛盾声明（同一实体在不同页面中的不一致描述）\n"
            "2. 过时信息（与最新 source 冲突的内容）\n"
            "3. 孤立页面（无入链也无出链的页面）\n"
            "4. 缺失交叉引用（页面中提到但未创建链接的概念）\n"
            "对每个问题，给出具体位置和修复建议。"
        ),
        directory_structure={
            "pages": {
                "entities": "实体页",
                "concepts": "概念页",
                "syntheses": "综合页",
            },
            "sources": "原始来源文件",
            "attachments": "图片等非文本附件",
        },
    )

    def load(self, schema_path: Path) -> SchemaRules:
        """读取并解析 Schema.md.

        如果文件不存在或解析失败，返回默认 SchemaRules.
        """
        schema_path = Path(schema_path)
        if not schema_path.exists():
            return self.DEFAULT_RULES

        try:
            content = schema_path.read_text(encoding="utf-8")
            return self._parse(content)
        except Exception:
            return self.DEFAULT_RULES

    def validate(self, content: str) -> tuple[bool, list[str]]:
        """验证 Schema.md 格式，返回 (是否有效, 错误列表).

        验证规则：
        1. 必须包含至少一个页面类型定义（## Page Types 节）
        2. 页面类型不能为空
        3. 必须包含 frontmatter 字段定义（## Frontmatter Schema 节）
        4. Prompt 节不能为空（至少一个工作流 prompt）
        """
        errors: list[str] = []

        if not content or not content.strip():
            errors.append("Schema.md 内容为空")
            return False, errors

        # 检查 Page Types 节
        page_types = self._extract_page_types(content)
        if not page_types:
            errors.append("缺少页面类型定义（## Page Types）或页面类型列表为空")

        # 检查 Frontmatter Schema 节
        if "## Frontmatter Schema" not in content:
            errors.append("缺少 frontmatter 字段定义（## Frontmatter Schema）")

        # 检查至少一个 prompt 节
        has_prompt = any(
            section in content
            for section in ("## Ingest Prompt", "## Query Prompt", "## Lint Prompt")
        )
        if not has_prompt:
            errors.append("缺少工作流 prompt（## Ingest Prompt / Query Prompt / Lint Prompt 至少一个）")

        # 检查 frontmatter schema 中的 YAML 代码块是否有效
        fm_yaml = self._extract_yaml_block(content, "## Frontmatter Schema")
        if fm_yaml:
            try:
                yaml.safe_load(fm_yaml)
            except yaml.YAMLError as exc:
                errors.append(f"Frontmatter Schema YAML 格式错误: {exc}")

        return len(errors) == 0, errors

    def get_default_schema(self, template: str = "default") -> str:
        """返回默认 Schema.md 模板内容."""
        return WikiFS._SCHEMA_TEMPLATES.get(template, WikiFS.DEFAULT_SCHEMA_TEMPLATE)

    # ------------------------------------------------------------------ #
    #  内部解析方法
    # ------------------------------------------------------------------ #
    def _parse(self, content: str) -> SchemaRules:
        """将 Schema.md 内容解析为 SchemaRules."""
        page_types = self._extract_page_types(content)
        if not page_types:
            raise SchemaParseError("No page types found in Schema.md")

        frontmatter_schema = self._parse_frontmatter_schema(content)
        naming_conventions = self._parse_naming_conventions(content)
        directory_structure = self._parse_directory_structure(content)

        ingest_prompt = self._extract_section(content, "## Ingest Prompt")
        query_prompt = self._extract_section(content, "## Query Prompt")
        lint_prompt = self._extract_section(content, "## Lint Prompt")

        return SchemaRules(
            page_types=page_types,
            frontmatter_schema=frontmatter_schema,
            naming_conventions=naming_conventions,
            ingest_prompt=ingest_prompt or self.DEFAULT_RULES.ingest_prompt,
            query_prompt=query_prompt or self.DEFAULT_RULES.query_prompt,
            lint_prompt=lint_prompt or self.DEFAULT_RULES.lint_prompt,
            directory_structure=directory_structure,
        )

    def _extract_page_types(self, content: str) -> list[str]:
        """从 ## Page Types 节提取页面类型列表."""
        section = self._extract_section(content, "## Page Types")
        if not section:
            return []

        types: list[str] = []
        for line in section.splitlines():
            line = line.strip()
            # 匹配 markdown 列表项：- entity: description
            # 或 - entity
            m = re.match(r"^[-*]\s+(\w+)", line)
            if m:
                types.append(m.group(1))
        return types

    def _parse_frontmatter_schema(self, content: str) -> dict:
        """解析 ## Frontmatter Schema 节为字典."""
        yaml_block = self._extract_yaml_block(content, "## Frontmatter Schema")
        if not yaml_block:
            return dict(self.DEFAULT_RULES.frontmatter_schema)

        try:
            parsed = yaml.safe_load(yaml_block)
            if isinstance(parsed, dict):
                return parsed
        except yaml.YAMLError:
            pass

        return dict(self.DEFAULT_RULES.frontmatter_schema)

    def _parse_naming_conventions(self, content: str) -> dict:
        """解析 ## Naming Conventions 节."""
        section = self._extract_section(content, "## Naming Conventions")
        if not section:
            return dict(self.DEFAULT_RULES.naming_conventions)

        conventions: dict[str, str] = {}
        for line in section.splitlines():
            line = line.strip()
            # 匹配：- 实体页: entities/{Entity-Name}.md
            # 或 - entity: entities/{Entity-Name}.md
            m = re.match(r"^[-*]\s+(?:\w+\s*:\s*)?(\w+)\s*:\s*(.+)$", line)
            if m:
                conventions[m.group(1)] = m.group(2).strip()
        return conventions or dict(self.DEFAULT_RULES.naming_conventions)

    def _parse_directory_structure(self, content: str) -> dict:
        """解析 ## Directory Structure 节（如存在）."""
        section = self._extract_section(content, "## Directory Structure")
        if not section:
            return dict(self.DEFAULT_RULES.directory_structure)

        # 简单解析：提取 YAML 代码块或列表项
        yaml_block = self._extract_yaml_block_from_section(section)
        if yaml_block:
            try:
                parsed = yaml.safe_load(yaml_block)
                if isinstance(parsed, dict):
                    return parsed
            except yaml.YAMLError:
                pass

        return dict(self.DEFAULT_RULES.directory_structure)

    def _extract_section(self, content: str, heading: str) -> str:
        """提取 markdown 中指定 heading 到下一个同级 heading 之间的内容."""
        pattern = re.compile(
            re.escape(heading) + r"\s*\n(.*?)(?=\n## |\Z)",
            re.DOTALL,
        )
        m = pattern.search(content)
        if m:
            return m.group(1).strip()
        return ""

    def _extract_yaml_block(self, content: str, heading: str) -> str:
        """从指定 heading 节中提取 ```yaml ... ``` 代码块."""
        section = self._extract_section(content, heading)
        return self._extract_yaml_block_from_section(section)

    def _extract_yaml_block_from_section(self, section: str) -> str:
        """从文本中提取第一个 YAML 代码块."""
        pattern = re.compile(r"```yaml\s*\n(.*?)\n```", re.DOTALL)
        m = pattern.search(section)
        if m:
            return m.group(1).strip()
        return ""


# ---------------------------------------------------------------------- #
#  异常
# ---------------------------------------------------------------------- #
class SchemaLoaderError(Exception):
    """SchemaLoader 基础异常."""


class SchemaParseError(SchemaLoaderError):
    """Schema.md 解析失败."""
