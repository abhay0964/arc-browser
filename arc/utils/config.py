"""Configuration management for Arc Browser."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


def _find_base_dir() -> Path:
    env_base = os.environ.get("ARC_BASE_DIR")
    if env_base:
        return Path(env_base).resolve()
    # Walk up from this file to find pyproject.toml
    here = Path(__file__).resolve()
    for parent in [here.parent.parent.parent, Path.cwd()]:
        if (parent / "pyproject.toml").exists():
            return parent
    return Path.cwd()


class ArcSettings(BaseSettings):
    """Runtime settings loaded from environment, .env, and config/default.yaml."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Core directories
    arc_base_dir: Path = Field(default_factory=_find_base_dir)
    arc_db_path: Path = Field(default=Path("cache/arc.db"))
    arc_cache_dir: Path = Field(default=Path("cache"))
    arc_reports_dir: Path = Field(default=Path("reports"))
    arc_logs_dir: Path = Field(default=Path("logs"))
    arc_models_dir: Path = Field(default=Path("models"))

    # Logging
    arc_log_level: str = Field(default="INFO")

    # Search providers
    brave_api_key: str = Field(default="")
    tavily_api_key: str = Field(default="")
    serper_api_key: str = Field(default="")
    searxng_url: str = Field(default="")
    arc_enable_wikipedia: bool = Field(default=True)
    arc_enable_arxiv: bool = Field(default=True)

    # Browser
    arc_browser_timeout_ms: int = Field(default=25000, ge=3000, le=120000)
    arc_browser_max_concurrent: int = Field(default=2, ge=1, le=4)
    arc_respect_robots: bool = Field(default=True)
    arc_user_agent: str = Field(
        default="ArcBrowser/0.1 (+https://github.com/arc-browser/arc-browser)"
    )

    # LLM (CPU-only llama.cpp)
    arc_llm_enabled: bool = Field(default=True)
    arc_llm_model_path: str = Field(default="")
    arc_llm_backend: str = Field(default="auto")  # auto | python | cli
    arc_llama_cli_path: str = Field(default="")
    arc_llm_n_ctx: int = Field(default=2048, ge=512, le=8192)
    arc_llm_n_threads: int = Field(default=2, ge=1, le=16)
    arc_llm_max_tokens: int = Field(default=512, ge=32, le=2048)
    arc_llm_temperature: float = Field(default=0.2, ge=0.0, le=1.5)
    arc_llm_timeout_sec: int = Field(default=90, ge=10, le=600)
    arc_llm_unload_after_use: bool = Field(default=True)

    # Storage & Limits
    arc_cache_ttl_seconds: int = Field(default=86400, ge=60)
    arc_max_page_content_chars: int = Field(default=50000, ge=1000)
    arc_max_pdf_pages: int = Field(default=50, ge=1, le=500)
    arc_max_cache_mb: int = Field(default=512, ge=32)

    def resolve_path(self, p: Path | str) -> Path:
        path = Path(p)
        if path.is_absolute():
            return path
        return (self.arc_base_dir / path).resolve()

    @property
    def db_path(self) -> Path:
        return self.resolve_path(self.arc_db_path)

    @property
    def cache_dir(self) -> Path:
        return self.resolve_path(self.arc_cache_dir)

    @property
    def reports_dir(self) -> Path:
        return self.resolve_path(self.arc_reports_dir)

    @property
    def logs_dir(self) -> Path:
        return self.resolve_path(self.arc_logs_dir)

    @property
    def models_dir(self) -> Path:
        return self.resolve_path(self.arc_models_dir)

    @property
    def prompts_dir(self) -> Path:
        return self.resolve_path("prompts")

    def ensure_dirs(self) -> None:
        for d in (self.cache_dir, self.reports_dir, self.logs_dir, self.models_dir):
            d.mkdir(parents=True, exist_ok=True)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)

    def load_default_yaml(self) -> dict[str, Any]:
        yaml_path = self.resolve_path("config/default.yaml")
        if yaml_path.exists():
            with yaml_path.open("r", encoding="utf-8") as f:
                return yaml.safe_load(f) or {}
        return {}


@lru_cache(maxsize=1)
def get_settings() -> ArcSettings:
    """Return cached ArcSettings instance."""
    base = _find_base_dir()
    env_file = base / ".env"
    if env_file.exists():
        return ArcSettings(_env_file=str(env_file))
    return ArcSettings()
