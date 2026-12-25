"""Programmatic JSON and Python SDK integration layer for Zyron AI assistant."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from arc.browser.engine import BrowserEngine
from arc.extraction.pdf_extractor import extract_pdf_from_file
from arc.llm.client import LocalLLMClient
from arc.reports.generator import ReportGenerator
from arc.research.pipeline import ResearchEngine
from arc.search.manager import SearchManager
from arc.storage.db import ArcStorage
from arc.utils.security import sanitize_untrusted_text
from arc.utils.system import inspect_system


class ZyronRequest(BaseModel):
    """Validated JSON request schema from Zyron."""

    task: Literal[
        "search",
        "deep_search",
        "research",
        "deep_research",
        "extract_page",
        "extract_pdf",
        "research_status",
        "get_report",
        "get_sources",
        "health",
    ]
    query: str = ""
    url: str = ""
    path: str = ""
    research_id: str = ""
    depth: Literal["basic", "deep"] = "deep"
    limit: int = Field(default=10, ge=1, le=25)
    format: Literal["markdown", "md", "json", "txt"] = "markdown"
    output: Literal["json", "text"] = "json"


class ZyronClient:
    """Local process-based Python SDK for Zyron to call Arc Browser directly."""

    def __init__(self, db_path: Path | str | None = None) -> None:
        self.storage = ArcStorage(db_path=db_path)
        self.search_manager = SearchManager(self.storage)
        self.browser = BrowserEngine()
        self.llm = LocalLLMClient()
        self.research_engine = ResearchEngine(
            storage=self.storage,
            search_manager=self.search_manager,
            browser=self.browser,
            llm=self.llm,
        )
        self.reports = ReportGenerator(self.storage)

    def handle_json(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Synchronous entrypoint for Zyron JSON requests."""
        return asyncio.run(self.handle_async(payload))

    async def handle_async(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Asynchronous entrypoint for Zyron JSON requests."""
        try:
            req = ZyronRequest.model_validate(payload)
        except Exception as exc:
            return {
                "status": "error",
                "error": f"Invalid Zyron request: {exc}",
                "findings": [],
                "sources": [],
                "limitations": [],
            }

        if req.task == "health":
            return {
                "status": "success",
                "task": "health",
                "system": inspect_system().to_dict(),
                "llm": self.llm.status(),
                "providers": self.search_manager.provider_status(),
                "storage": self.storage.cache_stats(),
            }

        if req.task == "search":
            if not req.query.strip():
                return {"status": "error", "error": "Field 'query' is required for search."}
            res = await self.search_manager.search(req.query, limit=req.limit)
            return {
                "status": "success",
                "task": "search",
                "query": req.query,
                "summary": f"Found {len(res['results'])} results.",
                "findings": res["results"],
                "sources": [r["url"] for r in res["results"]],
                "limitations": res.get("warnings", []),
            }

        if req.task == "deep_search":
            if not req.query.strip():
                return {"status": "error", "error": "Field 'query' is required for deep_search."}
            _, queries, note = self.research_engine._plan_queries(req.query, "deep")
            res = await self.search_manager.multi_search(queries, limit_per_query=req.limit)
            warnings = list(res.get("warnings", []))
            if note:
                warnings.append(note)
            return {
                "status": "success",
                "task": "deep_search",
                "query": req.query,
                "queries_executed": queries,
                "findings": res["results"][: req.limit],
                "sources": [r["url"] for r in res["results"][: req.limit]],
                "limitations": warnings,
            }

        if req.task in ("research", "deep_research"):
            if not req.query.strip():
                return {"status": "error", "error": "Field 'query' is required for research."}
            depth = "deep" if req.task == "deep_research" else req.depth
            res = await self.research_engine.run(req.query, depth=depth)
            return {
                "status": "success" if res.get("status") == "completed" else "error",
                "task": req.task,
                "research_id": res.get("research_id"),
                "query": req.query,
                "summary": res.get("summary", ""),
                "findings": res.get("findings", {}),
                "sources": res.get("sources", []),
                "limitations": res.get("limitations", []),
                "error": res.get("error"),
            }

        if req.task == "extract_page":
            if not req.url.strip():
                return {"status": "error", "error": "Field 'url' is required for extract_page."}
            fetched = await self.browser.fetch(req.url)
            if fetched.error:
                return {"status": "error", "task": "extract_page", "url": req.url, "error": fetched.error}
            data = fetched.to_dict()
            return {
                "status": "success",
                "task": "extract_page",
                "url": fetched.final_url,
                "data": data,
            }

        if req.task == "extract_pdf":
            if req.path.strip():
                try:
                    pdf = extract_pdf_from_file(req.path)
                except Exception as exc:
                    return {"status": "error", "task": "extract_pdf", "error": str(exc)}
                hits = pdf.search(req.query) if req.query.strip() else []
                return {
                    "status": "success",
                    "task": "extract_pdf",
                    "source": pdf.source,
                    "data": pdf.to_dict(),
                    "search_hits": hits,
                    "limitations": ["OCR is not supported; only embedded PDF text is extracted."],
                }
            if req.url.strip():
                fetched = await self.browser.fetch(req.url)
                if fetched.error or not fetched.pdf:
                    return {
                        "status": "error",
                        "task": "extract_pdf",
                        "error": fetched.error or "Target URL did not return a PDF.",
                    }
                hits = fetched.pdf.search(req.query) if req.query.strip() else []
                return {
                    "status": "success",
                    "task": "extract_pdf",
                    "source": fetched.final_url,
                    "data": fetched.pdf.to_dict(),
                    "search_hits": hits,
                    "limitations": ["OCR is not supported; only embedded PDF text is extracted."],
                }
            return {"status": "error", "error": "Provide 'path' or 'url' for extract_pdf."}

        if req.task == "research_status":
            if not req.research_id.strip():
                return {"status": "error", "error": "Field 'research_id' is required."}
            job = self.storage.get_job(req.research_id)
            if not job:
                return {"status": "error", "error": f"Research ID '{req.research_id}' not found."}
            return {"status": "success", "task": "research_status", "job": job}

        if req.task == "get_report":
            if not req.research_id.strip():
                return {"status": "error", "error": "Field 'research_id' is required."}
            try:
                content, path = self.reports.generate_and_save(req.research_id, fmt=req.format)
                return {
                    "status": "success",
                    "task": "get_report",
                    "research_id": req.research_id,
                    "format": req.format,
                    "file_path": str(path),
                    "content": content,
                }
            except Exception as exc:
                return {"status": "error", "task": "get_report", "error": str(exc)}

        if req.task == "get_sources":
            if not req.research_id.strip():
                return {"status": "error", "error": "Field 'research_id' is required."}
            sources = self.storage.get_sources(req.research_id)
            return {
                "status": "success",
                "task": "get_sources",
                "research_id": req.research_id,
                "sources": sources,
            }

        return {"status": "error", "error": f"Unsupported task: {req.task}"}
