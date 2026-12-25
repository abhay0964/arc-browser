"""Basic and deep research pipeline with source deduplication and claim verification."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from arc.browser.engine import BrowserEngine
from arc.llm.client import LocalLLMClient
from arc.search.manager import SearchManager
from arc.storage.db import ArcStorage
from arc.utils.config import get_settings
from arc.utils.logging import get_logger
from arc.utils.security import normalize_url, sanitize_untrusted_text

logger = get_logger(__name__)


def _load_prompt(name: str) -> str:
    path = get_settings().prompts_dir / name
    if path.exists():
        return path.read_text(encoding="utf-8")
    return ""


def _extractive_key_points(text: str, query: str, max_points: int = 4) -> list[str]:
    """Deterministic fallback key-point extractor when LLM is unavailable."""
    if not text:
        return []
    q_terms = {w.lower() for w in re.findall(r"[a-zA-Z0-9]{3,}", query)}
    sentences = re.split(r"(?<=[.!?])\s+", text.replace("\n", " "))
    scored: list[tuple[int, str]] = []
    for sent in sentences:
        s = sent.strip()
        if len(s) < 40 or len(s) > 400:
            continue
        words = {w.lower() for w in re.findall(r"[a-zA-Z0-9]{3,}", s)}
        score = len(words & q_terms)
        scored.append((score, s))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [s for _, s in scored[:max_points]]


class ResearchEngine:
    """Orchestrates basic and deep research workflows."""

    def __init__(
        self,
        storage: ArcStorage | None = None,
        search_manager: SearchManager | None = None,
        browser: BrowserEngine | None = None,
        llm: LocalLLMClient | None = None,
    ) -> None:
        self.storage = storage or ArcStorage()
        self.search_manager = search_manager or SearchManager(self.storage)
        self.browser = browser or BrowserEngine()
        self.llm = llm or LocalLLMClient()

    async def run(self, query: str, depth: str = "basic") -> dict[str, Any]:
        """Execute a basic or deep research job and persist results."""
        depth = depth.lower()
        if depth not in ("basic", "deep"):
            raise ValueError("Research depth must be 'basic' or 'deep'.")

        job_id = self.storage.create_job(query=query, depth=depth)
        limitations: list[str] = []

        try:
            subtopics, queries, llm_plan_note = self._plan_queries(query, depth)
            if llm_plan_note:
                limitations.append(llm_plan_note)

            limit_per_q = 5 if depth == "basic" else 6
            search_data = await self.search_manager.multi_search(
                queries=queries, limit_per_query=limit_per_q
            )
            limitations.extend(search_data.get("warnings", []))

            candidates = search_data.get("results", [])
            max_fetch = 3 if depth == "basic" else 6
            fetched_sources = await self._fetch_and_deduplicate(candidates[:max_fetch])

            analyzed_sources: list[dict[str, Any]] = []
            for src in fetched_sources:
                if src.get("error") or not src.get("text"):
                    analyzed_sources.append(src)
                    continue
                if src.get("is_duplicate"):
                    src["key_points"] = []
                    src["analysis_note"] = "Duplicate content; excluded from independent corroboration."
                    analyzed_sources.append(src)
                    continue
                pts, note = self._analyze_source(query, src)
                if note:
                    limitations.append(note)
                src["key_points"] = pts
                analyzed_sources.append(src)

            synthesis, synth_note = self._synthesize(query, analyzed_sources, limitations)
            if synth_note:
                limitations.append(synth_note)

            # Deduplicate limitations
            limitations = list(dict.fromkeys(lim for lim in limitations if lim))

            self.storage.save_sources(job_id, analyzed_sources)

            result = {
                "research_id": job_id,
                "status": "completed",
                "query": query,
                "depth": depth,
                "subtopics": subtopics,
                "queries_executed": queries,
                "providers_used": search_data.get("providers_used", []),
                "summary": synthesis["summary"],
                "findings": {
                    "verified": synthesis["verified_claims"],
                    "single_source": synthesis["single_source_claims"],
                    "conflicting": synthesis["conflicting_claims"],
                    "unverified": synthesis.get("unverified_claims", []),
                    "missing": synthesis["missing_information"],
                },
                "sources": [
                    {
                        "url": s["url"],
                        "title": s.get("title", ""),
                        "provider": s.get("provider", ""),
                        "relevance_score": s.get("relevance_score", 0.0),
                        "is_duplicate": bool(s.get("is_duplicate", False)),
                        "key_points": s.get("key_points", []),
                        "error": s.get("error"),
                    }
                    for s in analyzed_sources
                ],
                "limitations": limitations,
            }

            self.storage.save_research_result(job_id, result)
            self.storage.update_job(job_id, status="completed", summary=synthesis["summary"])
            return result
        except Exception as exc:
            logger.exception("Research job %s failed", job_id)
            self.storage.update_job(job_id, status="failed", error=str(exc))
            return {
                "research_id": job_id,
                "status": "failed",
                "query": query,
                "depth": depth,
                "error": str(exc),
                "limitations": limitations,
            }

    def _plan_queries(self, query: str, depth: str) -> tuple[list[str], list[str], str | None]:
        if depth == "basic":
            return [query], [query], None

        llm_status = self.llm.status()
        if not llm_status.get("ready_to_test"):
            return (
                [query],
                [query, f"{query} overview", f"{query} challenges limitations"],
                "Local LLM not ready; used deterministic query expansion.",
            )

        tpl = _load_prompt("query_expansion.txt")
        prompt = tpl.format(topic=query) if tpl else f"Expand topic into JSON queries: {query}"
        data, resp = self.llm.generate_json(prompt, max_tokens=256)
        if data and isinstance(data.get("queries"), list) and data["queries"]:
            subtopics = [str(s) for s in data.get("subtopics", [query])[:4]]
            queries = [query] + [str(q) for q in data["queries"][:4] if str(q).strip()]
            # Deduplicate preserving order
            queries = list(dict.fromkeys(queries))
            return subtopics, queries, None

        return (
            [query],
            [query, f"{query} overview", f"{query} architecture"],
            f"LLM query expansion fallback used ({resp.error or 'invalid JSON'}).",
        )

    async def _fetch_and_deduplicate(
        self, candidates: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        seen_hashes: set[str] = set()

        for item in candidates:
            url = item["url"]
            norm = item.get("normalized_url") or normalize_url(url)
            cached_page = self.storage.get_extracted_page(norm)

            if cached_page and cached_page.get("content"):
                text = cached_page["content"]
                title = cached_page.get("title") or item.get("title", "")
                chash = cached_page["content_hash"]
                err = None
            else:
                fetch_res = await self.browser.fetch(url)
                err = fetch_res.error
                if fetch_res.is_pdf and fetch_res.pdf:
                    text = fetch_res.pdf.full_text
                    title = fetch_res.pdf.title or item.get("title", "")
                    self.storage.save_pdf_metadata(
                        source_url=fetch_res.final_url,
                        title=title,
                        author=fetch_res.pdf.author,
                        page_count=fetch_res.pdf.total_pages,
                        extracted_pages=fetch_res.pdf.extracted_pages,
                        metadata=fetch_res.pdf.metadata,
                    )
                elif fetch_res.page:
                    text = fetch_res.page.text
                    title = fetch_res.page.title or item.get("title", "")
                else:
                    text = ""
                    title = item.get("title", "")

                if text:
                    chash = self.storage.save_extracted_page(
                        url=fetch_res.final_url,
                        normalized_url=norm,
                        title=title,
                        content=text,
                    )
                else:
                    chash = hashlib.sha256(norm.encode()).hexdigest()[:16]

            is_dup = False
            if text and chash in seen_hashes:
                is_dup = True
            elif text:
                seen_hashes.add(chash)

            results.append(
                {
                    "url": url,
                    "normalized_url": norm,
                    "domain": urlparse(url).netloc.lower(),
                    "title": title,
                    "provider": item.get("provider", ""),
                    "snippet": item.get("snippet", ""),
                    "relevance_score": item.get("relevance_score", 0.0),
                    "text": text,
                    "content_hash": chash,
                    "is_duplicate": is_dup,
                    "error": err,
                }
            )
        return results

    def _analyze_source(self, query: str, src: dict[str, Any]) -> tuple[list[str], str | None]:
        llm_status = self.llm.status()
        text = src.get("text", "")
        if not llm_status.get("ready_to_test"):
            return _extractive_key_points(text, query), None

        tpl = _load_prompt("page_analysis.txt")
        safe_content = sanitize_untrusted_text(text, max_chars=3000)
        prompt = tpl.format(query=query, url=src["url"], content=safe_content)
        data, resp = self.llm.generate_json(prompt, max_tokens=300)
        if data and isinstance(data.get("key_points"), list):
            pts = [str(p).strip() for p in data["key_points"] if str(p).strip()][:5]
            return pts, None
        return _extractive_key_points(text, query), (
            f"Extractive fallback used for {src['url']} ({resp.error or 'non-JSON LLM output'})."
        )

    def _synthesize(
        self,
        query: str,
        sources: list[dict[str, Any]],
        limitations: list[str],
    ) -> tuple[dict[str, Any], str | None]:
        independent = [
            s for s in sources if not s.get("is_duplicate") and s.get("key_points")
        ]
        if not independent:
            return (
                {
                    "summary": f"No usable source content could be extracted for '{query}'.",
                    "verified_claims": [],
                    "single_source_claims": [],
                    "conflicting_claims": [],
                    "unverified_claims": [],
                    "missing_information": [
                        "No independent sources with extractable text were retrieved."
                    ],
                },
                "Insufficient extracted evidence for synthesis.",
            )

        llm_status = self.llm.status()
        if llm_status.get("ready_to_test"):
            blocks = []
            for idx, s in enumerate(independent[:5], start=1):
                pts = "\n".join(f"- {p}" for p in s["key_points"][:4])
                blocks.append(f"[{idx}] {s['title']} ({s['url']})\n{pts}")
            tpl = _load_prompt("research_synthesis.txt")
            prompt = tpl.format(query=query, sources_block="\n\n".join(blocks))
            data, resp = self.llm.generate_json(prompt, max_tokens=450)
            if data and isinstance(data.get("summary"), str):
                return (
                    {
                        "summary": data.get("summary", ""),
                        "verified_claims": list(data.get("verified_claims", [])),
                        "single_source_claims": list(data.get("single_source_claims", [])),
                        "conflicting_claims": list(data.get("conflicting_claims", [])),
                        "unverified_claims": list(data.get("unverified_claims", [])),
                        "missing_information": list(data.get("missing_information", [])),
                    },
                    None,
                )
            note = f"Deterministic synthesis fallback used ({resp.error or 'non-JSON LLM output'})."
        else:
            note = "Local LLM not ready; used deterministic multi-source synthesis."

        # Deterministic synthesis fallback
        all_points: list[dict[str, str]] = []
        for s in independent:
            for pt in s["key_points"]:
                all_points.append({"claim": pt, "url": s["url"], "title": s.get("title", "")})

        if len(independent) >= 2:
            summary = (
                f"Retrieved {len(independent)} independent sources for '{query}'. "
                f"Key findings are compiled from verified URLs below."
            )
        else:
            summary = (
                f"Retrieved 1 independent source for '{query}'. "
                f"Claims are currently single-source and require additional corroboration."
            )

        single_claims = [f"{p['claim']} (Source: {p['url']})" for p in all_points[:10]]
        missing = (
            ["Only one independent source was available; multi-source corroboration is missing."]
            if len(independent) < 2
            else []
        )
        return (
            {
                "summary": summary,
                "verified_claims": [],
                "single_source_claims": single_claims,
                "conflicting_claims": [],
                "unverified_claims": [],
                "missing_information": missing,
            },
            note,
        )
