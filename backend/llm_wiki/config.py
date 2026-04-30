"""配置管理 —— config.yaml 读写、环境变量覆盖、Pydantic 模型验证."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

import yaml
from pydantic import BaseModel, Field


class BudgetConfig(BaseModel):
    """预算配置."""

    monthly_limit_usd: float = 50.0
    alert_threshold_percent: float = 80.0
    hard_stop_percent: float = 100.0


class LLMConfig(BaseModel):
    """LLM 配置."""

    default_model: str = "claude-sonnet-4-7"
    budget_model: str = "claude-haiku-4-5"


class IngestConfig(BaseModel):
    """Ingest 工作流配置."""

    max_file_size_mb: int = 50
    supported_types: list[str] = Field(default_factory=lambda: ["pdf", "md", "txt", "png", "jpg"])


class LintConfig(BaseModel):
    """Lint 工作流配置."""

    batch_size: int = 50
    auto_trigger: bool = False


class AppConfig(BaseModel):
    """应用全局配置.

    注意：ANTHROPIC_API_KEY 通过环境变量读取，不存储在 config.yaml 中.
    """

    version: int = 1
    budget: BudgetConfig = Field(default_factory=BudgetConfig)
    llm: LLMConfig = Field(default_factory=LLMConfig)
    ingest: IngestConfig = Field(default_factory=IngestConfig)
    lint: LintConfig = Field(default_factory=LintConfig)

    @property
    def anthropic_api_key(self) -> Optional[str]:
        """从环境变量读取 Anthropic API Key."""
        return os.environ.get("ANTHROPIC_API_KEY")

    @property
    def anthropic_base_url(self) -> Optional[str]:
        """从环境变量读取自定义 LLM API Base URL."""
        return os.environ.get("ANTHROPIC_BASE_URL")

    @property
    def anthropic_default_model(self) -> str:
        """从环境变量读取默认模型，回退到配置值."""
        return os.environ.get("ANTHROPIC_MODEL") or self.llm.default_model


class ConfigManager:
    """配置管理器 —— 负责 config.yaml 的读写和验证."""

    def __init__(self, data_dir: Path) -> None:
        self.data_dir = Path(data_dir)
        self.config_path = self.data_dir / "config.yaml"
        self._config: Optional[AppConfig] = None

    def load(self) -> AppConfig:
        """从文件系统加载配置.

        如果 config.yaml 不存在，返回默认配置.
        如果文件存在但格式错误，抛出 ConfigValidationError.
        """
        if self._config is not None:
            return self._config

        if not self.config_path.exists():
            self._config = AppConfig()
            return self._config

        raw = self.config_path.read_text(encoding="utf-8")
        try:
            data = yaml.safe_load(raw) or {}
        except yaml.YAMLError as exc:
            raise ConfigValidationError(f"Invalid YAML in {self.config_path}: {exc}") from exc

        if not isinstance(data, dict):
            raise ConfigValidationError(
                f"Config file must contain a mapping, got {type(data).__name__}"
            )

        try:
            self._config = AppConfig.model_validate(data)
        except Exception as exc:
            raise ConfigValidationError(f"Config validation failed: {exc}") from exc

        return self._config

    def save(self, config: Optional[AppConfig] = None) -> None:
        """保存配置到 config.yaml.

        注意：不会保存 anthropic_api_key（它来自环境变量）.
        """
        if config is None:
            config = self._config if self._config is not None else AppConfig()

        self.data_dir.mkdir(parents=True, exist_ok=True)

        # 序列化为字典
        data = config.model_dump()
        # 确保不意外写入 API key
        data.pop("anthropic_api_key", None)

        raw = yaml.safe_dump(data, sort_keys=False, allow_unicode=True, default_flow_style=False)
        self.config_path.write_text(raw, encoding="utf-8")
        self._config = config

    def reload(self) -> AppConfig:
        """强制重新加载配置（清除缓存）."""
        self._config = None
        return self.load()

    def ensure_default(self) -> AppConfig:
        """确保 config.yaml 存在，如果不存在则创建默认配置."""
        if not self.config_path.exists():
            default = AppConfig()
            self.save(default)
            return default
        return self.load()


# ---------------------------------------------------------------------- #
#  异常
# ---------------------------------------------------------------------- #
class ConfigError(Exception):
    """配置管理基础异常."""


class ConfigValidationError(ConfigError):
    """配置验证失败."""
