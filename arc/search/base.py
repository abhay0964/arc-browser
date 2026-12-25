"""Base classes and models for modular search providers."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class SearchFilter:
    """Optional search filters."""

    language: str | None = None
    time_range: str | None = None  # e.g. "day", "week", "month", "year"
    site: str | None = None
    offset: int = 0


@dataclass
class SearchResult:
    """Normalized search result across all providers."""

    url: str
    normalized_url: str
    title: str
    snippet: str
    provider: str
    rank: int = 0
    relevance_score: float = 0.0
    published_date: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class BaseSearchProvider(ABC):
    """Abstract base class for documented search API adapters."""

    name: str = "base"
    requires_api_key: bool = False
    api_key_env: str = ""

    @abstractmethod
    def is_configured(self) -> bool:
        """Return True if this provider has all required configuration/keys."""

    @abstractmethod
    async def search(
        self, query: str, limit: int = 10, filters: SearchFilter | None = None
    ) -> list[SearchResult]:
        """Execute a search query and return normalized SearchResult items."""
