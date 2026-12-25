"""Search manager coordinating concurrent multi-provider search, deduplication, and scoring."""

from __future__ import annotations

import asyncio
from typing import Any

from arc.search.base import BaseSearchProvider, SearchFilter, SearchResult
from arc.search.providers import (
    ArxivSearchProvider,
    BraveSearchProvider,
    SearXNGSearchProvider,
    SerperSearchProvider,
    TavilySearchProvider,
    WikipediaSearchProvider,
)
from arc.storage.db import ArcStorage
from arc.utils.logging import get_logger

logger = get_logger(__name__)


class SearchManager:
    """Coordinates search across configured providers with deduplication and caching."""

    def __init__(self, storage: ArcStorage | None = None) -> None:
        self.storage = storage
        self.providers: list[BaseSearchProvider] = [
            BraveSearchProvider(),
            TavilySearchProvider(),
            SerperSearchProvider(),
            SearXNGSearchProvider(),
            WikipediaSearchProvider(),
            ArxivSearchProvider(),
        ]

    def provider_status(self) -> list[dict[str, Any]]:
        return [
            {
                "name": p.name,
                "configured": p.is_configured(),
                "requires_api_key": p.requires_api_key,
                "env_var": p.api_key_env,
            }
            for p in self.providers
        ]

    def active_providers(self, requested: list[str] | None = None) -> list[BaseSearchProvider]:
        configured = [p for p in self.providers if p.is_configured()]
        if requested:
            req_set = {r.lower() for r in requested}
            return [p for p in configured if p.name in req_set]
        return configured

    def unconfigured_web_providers(self) -> list[str]:
        return [
            f"{p.name} ({p.api_key_env})"
            for p in self.providers
            if not p.is_configured() and p.api_key_env
        ]

    async def search(
        self,
        query: str,
        limit: int = 10,
        providers: list[str] | None = None,
        filters: SearchFilter | None = None,
        use_cache: bool = True,
    ) -> dict[str, Any]:
        """Run a search across active providers concurrently, normalize, and deduplicate."""
        active = self.active_providers(providers)
        if not active:
            return {
                "query": query,
                "results": [],
                "providers_used": [],
                "warnings": [
                    "No search providers are active. Configure BRAVE_API_KEY, TAVILY_API_KEY, "
                    "SERPER_API_KEY, or SEARXNG_URL in .env, or enable Wikipedia/arXiv."
                ],
            }

        cache_key = f"{query}|{limit}|{','.join(p.name for p in active)}"
        if use_cache and self.storage:
            cached = self.storage.cache_get(cache_key, namespace="search")
            if cached:
                return cached

        tasks = [self._safe_search(p, query, limit, filters) for p in active]
        batches = await asyncio.gather(*tasks)

        merged: dict[str, SearchResult] = {}
        warnings: list[str] = []
        used: list[str] = []

        for provider, (items, err) in zip(active, batches):
            if err:
                warnings.append(f"{provider.name}: {err}")
                continue
            used.append(provider.name)
            for item in items:
                norm = item.normalized_url
                if norm in merged:
                    # Boost relevance slightly when corroborated by multiple providers
                    existing = merged[norm]
                    existing.relevance_score = round(
                        min(1.0, existing.relevance_score + 0.1), 4
                    )
                    existing.metadata.setdefault("also_in", []).append(provider.name)
                else:
                    merged[norm] = item

        # Score boost for query term overlap in title/snippet
        q_terms = {t.lower() for t in query.split() if len(t) > 2}
        for res in merged.values():
            hay = f"{res.title} {res.snippet}".lower()
            overlap = sum(1 for t in q_terms if t in hay)
            res.relevance_score = round(res.relevance_score + 0.05 * overlap, 4)

        sorted_results = sorted(
            merged.values(), key=lambda r: r.relevance_score, reverse=True
        )[:limit]

        if not any(p.requires_api_key or p.name == "searxng" for p in active):
            warnings.append(
                "Only built-in reference providers (Wikipedia/arXiv) are active. "
                "Add BRAVE_API_KEY, TAVILY_API_KEY, SERPER_API_KEY, or SEARXNG_URL in .env for general web search."
            )

        payload = {
            "query": query,
            "results": [r.to_dict() for r in sorted_results],
            "providers_used": used,
            "warnings": warnings,
        }

        if self.storage:
            self.storage.record_search(query, used, len(sorted_results))
            if use_cache and sorted_results:
                self.storage.cache_set(cache_key, payload, namespace="search")

        return payload

    async def multi_search(
        self,
        queries: list[str],
        limit_per_query: int = 8,
        providers: list[str] | None = None,
    ) -> dict[str, Any]:
        """Execute multiple queries and merge/deduplicate results."""
        batches = await asyncio.gather(
            *[self.search(q, limit=limit_per_query, providers=providers) for q in queries]
        )
        merged: dict[str, dict[str, Any]] = {}
        all_warnings: list[str] = []
        providers_used: set[str] = set()

        for batch in batches:
            providers_used.update(batch.get("providers_used", []))
            all_warnings.extend(batch.get("warnings", []))
            for item in batch.get("results", []):
                norm = item["normalized_url"]
                if norm not in merged:
                    merged[norm] = item

        results = sorted(
            merged.values(), key=lambda r: r.get("relevance_score", 0.0), reverse=True
        )
        return {
            "queries": queries,
            "results": results,
            "providers_used": sorted(providers_used),
            "warnings": list(dict.fromkeys(all_warnings)),
        }

    @staticmethod
    async def _safe_search(
        provider: BaseSearchProvider,
        query: str,
        limit: int,
        filters: SearchFilter | None,
    ) -> tuple[list[SearchResult], str | None]:
        try:
            res = await provider.search(query, limit=limit, filters=filters)
            return res, None
        except Exception as exc:
            logger.warning("Search provider %s failed: %s", provider.name, exc)
            return [], str(exc)
