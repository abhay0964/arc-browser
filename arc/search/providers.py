"""Official/documented search API provider adapters."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from urllib.parse import quote_plus

import httpx

from arc.search.base import BaseSearchProvider, SearchFilter, SearchResult
from arc.utils.config import get_settings
from arc.utils.logging import get_logger
from arc.utils.security import normalize_url

logger = get_logger(__name__)


class BraveSearchProvider(BaseSearchProvider):
    name = "brave"
    requires_api_key = True
    api_key_env = "BRAVE_API_KEY"

    def is_configured(self) -> bool:
        return bool(get_settings().brave_api_key.strip())

    async def search(
        self, query: str, limit: int = 10, filters: SearchFilter | None = None
    ) -> list[SearchResult]:
        key = get_settings().brave_api_key.strip()
        if not key:
            return []
        q = f"site:{filters.site} {query}" if filters and filters.site else query
        params: dict[str, str | int] = {"q": q, "count": min(limit, 20)}
        if filters and filters.offset:
            params["offset"] = filters.offset
        if filters and filters.time_range:
            mapping = {"day": "pd", "week": "pw", "month": "pm", "year": "py"}
            if filters.time_range in mapping:
                params["freshness"] = mapping[filters.time_range]

        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(
                "https://api.search.brave.com/res/v1/web/search",
                params=params,
                headers={"Accept": "application/json", "X-Subscription-Token": key},
            )
            resp.raise_for_status()
            data = resp.json()

        results: list[SearchResult] = []
        for idx, item in enumerate(data.get("web", {}).get("results", [])[:limit], start=1):
            url = item.get("url", "")
            if not url:
                continue
            results.append(
                SearchResult(
                    url=url,
                    normalized_url=normalize_url(url),
                    title=item.get("title", ""),
                    snippet=item.get("description", ""),
                    provider=self.name,
                    rank=idx,
                    relevance_score=round(1.0 / (idx + 0.5), 4),
                    published_date=item.get("page_age", ""),
                )
            )
        return results


class TavilySearchProvider(BaseSearchProvider):
    name = "tavily"
    requires_api_key = True
    api_key_env = "TAVILY_API_KEY"

    def is_configured(self) -> bool:
        return bool(get_settings().tavily_api_key.strip())

    async def search(
        self, query: str, limit: int = 10, filters: SearchFilter | None = None
    ) -> list[SearchResult]:
        key = get_settings().tavily_api_key.strip()
        if not key:
            return []
        q = f"site:{filters.site} {query}" if filters and filters.site else query
        payload = {
            "api_key": key,
            "query": q,
            "max_results": min(limit, 20),
            "search_depth": "basic",
        }
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post("https://api.tavily.com/search", json=payload)
            resp.raise_for_status()
            data = resp.json()

        results: list[SearchResult] = []
        for idx, item in enumerate(data.get("results", [])[:limit], start=1):
            url = item.get("url", "")
            if not url:
                continue
            results.append(
                SearchResult(
                    url=url,
                    normalized_url=normalize_url(url),
                    title=item.get("title", ""),
                    snippet=item.get("content", ""),
                    provider=self.name,
                    rank=idx,
                    relevance_score=float(item.get("score") or round(1.0 / (idx + 0.5), 4)),
                )
            )
        return results


class SerperSearchProvider(BaseSearchProvider):
    name = "serper"
    requires_api_key = True
    api_key_env = "SERPER_API_KEY"

    def is_configured(self) -> bool:
        return bool(get_settings().serper_api_key.strip())

    async def search(
        self, query: str, limit: int = 10, filters: SearchFilter | None = None
    ) -> list[SearchResult]:
        key = get_settings().serper_api_key.strip()
        if not key:
            return []
        q = f"site:{filters.site} {query}" if filters and filters.site else query
        payload: dict[str, object] = {"q": q, "num": min(limit, 20)}
        if filters and filters.offset:
            payload["page"] = (filters.offset // max(1, limit)) + 1

        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(
                "https://google.serper.dev/search",
                json=payload,
                headers={"X-API-KEY": key, "Content-Type": "application/json"},
            )
            resp.raise_for_status()
            data = resp.json()

        results: list[SearchResult] = []
        for idx, item in enumerate(data.get("organic", [])[:limit], start=1):
            url = item.get("link", "")
            if not url:
                continue
            results.append(
                SearchResult(
                    url=url,
                    normalized_url=normalize_url(url),
                    title=item.get("title", ""),
                    snippet=item.get("snippet", ""),
                    provider=self.name,
                    rank=idx,
                    relevance_score=round(1.0 / (idx + 0.5), 4),
                    published_date=item.get("date", ""),
                )
            )
        return results


class SearXNGSearchProvider(BaseSearchProvider):
    name = "searxng"
    requires_api_key = False
    api_key_env = "SEARXNG_URL"

    def is_configured(self) -> bool:
        return bool(get_settings().searxng_url.strip())

    async def search(
        self, query: str, limit: int = 10, filters: SearchFilter | None = None
    ) -> list[SearchResult]:
        base = get_settings().searxng_url.strip().rstrip("/")
        if not base:
            return []
        q = f"site:{filters.site} {query}" if filters and filters.site else query
        params: dict[str, str | int] = {"q": q, "format": "json"}
        if filters and filters.language:
            params["language"] = filters.language
        if filters and filters.time_range:
            params["time_range"] = filters.time_range

        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(f"{base}/search", params=params)
            resp.raise_for_status()
            data = resp.json()

        results: list[SearchResult] = []
        for idx, item in enumerate(data.get("results", [])[:limit], start=1):
            url = item.get("url", "")
            if not url:
                continue
            results.append(
                SearchResult(
                    url=url,
                    normalized_url=normalize_url(url),
                    title=item.get("title", ""),
                    snippet=item.get("content", ""),
                    provider=self.name,
                    rank=idx,
                    relevance_score=float(item.get("score") or round(1.0 / (idx + 0.5), 4)),
                    published_date=item.get("publishedDate", ""),
                )
            )
        return results


class WikipediaSearchProvider(BaseSearchProvider):
    """Official MediaWiki API (no API key required)."""

    name = "wikipedia"
    requires_api_key = False
    api_key_env = ""

    def is_configured(self) -> bool:
        return get_settings().arc_enable_wikipedia

    async def search(
        self, query: str, limit: int = 10, filters: SearchFilter | None = None
    ) -> list[SearchResult]:
        settings = get_settings()
        if not settings.arc_enable_wikipedia:
            return []
        params = {
            "action": "query",
            "list": "search",
            "srsearch": query,
            "srlimit": min(limit, 20),
            "format": "json",
            "utf8": "1",
        }
        async with httpx.AsyncClient(
            timeout=12.0, headers={"User-Agent": settings.arc_user_agent}
        ) as client:
            resp = await client.get("https://en.wikipedia.org/w/api.php", params=params)
            resp.raise_for_status()
            data = resp.json()

        results: list[SearchResult] = []
        for idx, item in enumerate(data.get("query", {}).get("search", [])[:limit], start=1):
            title = item.get("title", "")
            if not title:
                continue
            url = f"https://en.wikipedia.org/wiki/{quote_plus(title.replace(' ', '_'))}"
            snippet = (
                item.get("snippet", "")
                .replace('<span class="searchmatch">', "")
                .replace("</span>", "")
            )
            results.append(
                SearchResult(
                    url=url,
                    normalized_url=normalize_url(url),
                    title=title,
                    snippet=snippet,
                    provider=self.name,
                    rank=idx,
                    relevance_score=round(0.85 / (idx + 0.5), 4),
                    published_date=item.get("timestamp", ""),
                )
            )
        return results


class ArxivSearchProvider(BaseSearchProvider):
    """Official arXiv Atom API (no API key required)."""

    name = "arxiv"
    requires_api_key = False
    api_key_env = ""

    def is_configured(self) -> bool:
        return get_settings().arc_enable_arxiv

    async def search(
        self, query: str, limit: int = 10, filters: SearchFilter | None = None
    ) -> list[SearchResult]:
        settings = get_settings()
        if not settings.arc_enable_arxiv:
            return []
        params = {
            "search_query": f"all:{query}",
            "start": filters.offset if filters else 0,
            "max_results": min(limit, 15),
        }
        async with httpx.AsyncClient(
            timeout=15.0, headers={"User-Agent": settings.arc_user_agent}
        ) as client:
            resp = await client.get("https://export.arxiv.org/api/query", params=params)
            resp.raise_for_status()

        ns = {"atom": "http://www.w3.org/2005/Atom"}
        root = ET.fromstring(resp.text)
        results: list[SearchResult] = []
        for idx, entry in enumerate(root.findall("atom:entry", ns)[:limit], start=1):
            id_el = entry.find("atom:id", ns)
            title_el = entry.find("atom:title", ns)
            summary_el = entry.find("atom:summary", ns)
            pub_el = entry.find("atom:published", ns)
            url = (id_el.text or "").strip() if id_el is not None else ""
            if not url:
                continue
            title = " ".join((title_el.text or "").split()) if title_el is not None else ""
            snippet = " ".join((summary_el.text or "").split())[:400] if summary_el is not None else ""
            results.append(
                SearchResult(
                    url=url,
                    normalized_url=normalize_url(url),
                    title=title,
                    snippet=snippet,
                    provider=self.name,
                    rank=idx,
                    relevance_score=round(0.8 / (idx + 0.5), 4),
                    published_date=(pub_el.text or "") if pub_el is not None else "",
                )
            )
        return results
