"""Tests for search provider adapters and SearchManager deduplication."""

import pytest

from arc.search.base import BaseSearchProvider, SearchFilter, SearchResult
from arc.search.manager import SearchManager
from arc.storage.db import ArcStorage


class _MockProviderA(BaseSearchProvider):
    name = "mock_a"

    def is_configured(self) -> bool:
        return True

    async def search(self, query: str, limit: int = 10, filters: SearchFilter | None = None):
        return [
            SearchResult(
                url="https://example.com/ai",
                normalized_url="https://example.com/ai",
                title="AI Overview",
                snippet="Artificial intelligence overview",
                provider=self.name,
                rank=1,
                relevance_score=0.7,
            )
        ]


class _MockProviderB(BaseSearchProvider):
    name = "mock_b"

    def is_configured(self) -> bool:
        return True

    async def search(self, query: str, limit: int = 10, filters: SearchFilter | None = None):
        return [
            SearchResult(
                url="https://example.com/ai/",
                normalized_url="https://example.com/ai",
                title="AI Overview",
                snippet="Artificial intelligence overview",
                provider=self.name,
                rank=1,
                relevance_score=0.6,
            ),
            SearchResult(
                url="https://example.org/agents",
                normalized_url="https://example.org/agents",
                title="AI Agents",
                snippet="How AI agents work",
                provider=self.name,
                rank=2,
                relevance_score=0.5,
            ),
        ]


@pytest.mark.asyncio
async def test_search_manager_dedup_and_scoring(tmp_path):
    storage = ArcStorage(db_path=tmp_path / "search.db")
    mgr = SearchManager(storage=storage)
    mgr.providers = [_MockProviderA(), _MockProviderB()]

    res = await mgr.search("AI agents", limit=10, use_cache=False)
    assert len(res["results"]) == 2
    assert set(res["providers_used"]) == {"mock_a", "mock_b"}
    # Corroborated URL should be boosted
    top = res["results"][0]
    assert top["normalized_url"] == "https://example.com/ai"
    assert "mock_b" in top["metadata"].get("also_in", [])
