"""Headless Chromium browser engine powered by Playwright.

Designed for CPU-only VPS environments:
- Single browser instance launched on demand and closed cleanly.
- Strict URL validation (SSRF protection).
- Robots.txt respect and per-domain rate limiting.
- No execution of untrusted page scripts beyond standard page rendering.
- No CAPTCHA/paywall/auth bypassing.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import asdict, dataclass, field
from typing import Any
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import httpx
from playwright.async_api import async_playwright

from arc.extraction.html_extractor import ExtractedPage, extract_html
from arc.extraction.pdf_extractor import ExtractedPdf, extract_pdf_from_bytes
from arc.utils.config import get_settings
from arc.utils.logging import get_logger
from arc.utils.security import SecurityError, validate_url

logger = get_logger(__name__)


@dataclass
class FetchResult:
    url: str
    final_url: str
    status_code: int
    content_type: str
    is_pdf: bool = False
    page: ExtractedPage | None = None
    pdf: ExtractedPdf | None = None
    error: str | None = None
    elapsed_ms: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "url": self.url,
            "final_url": self.final_url,
            "status_code": self.status_code,
            "content_type": self.content_type,
            "is_pdf": self.is_pdf,
            "page": self.page.to_dict() if self.page else None,
            "pdf": self.pdf.to_dict() if self.pdf else None,
            "error": self.error,
            "elapsed_ms": self.elapsed_ms,
        }


class BrowserEngine:
    """Async headless Chromium browser engine with resource and robots.txt controls."""

    def __init__(self, *, allow_private: bool = False) -> None:
        self.settings = get_settings()
        self.allow_private = allow_private
        self._robots_cache: dict[str, RobotFileParser | None] = {}
        self._last_domain_hit: dict[str, float] = {}
        self._semaphore = asyncio.Semaphore(self.settings.arc_browser_max_concurrent)

    async def _check_robots(self, url: str) -> bool:
        if not self.settings.arc_respect_robots:
            return True
        parsed = urlparse(url)
        origin = f"{parsed.scheme}://{parsed.netloc}"
        if origin not in self._robots_cache:
            rp = RobotFileParser()
            robots_url = f"{origin}/robots.txt"
            try:
                async with httpx.AsyncClient(timeout=5.0, follow_redirects=True) as client:
                    resp = await client.get(
                        robots_url, headers={"User-Agent": self.settings.arc_user_agent}
                    )
                    if resp.status_code == 200:
                        rp.parse(resp.text.splitlines())
                        self._robots_cache[origin] = rp
                    else:
                        self._robots_cache[origin] = None
            except Exception:
                self._robots_cache[origin] = None
        rp = self._robots_cache.get(origin)
        if rp is None:
            return True
        return rp.can_fetch(self.settings.arc_user_agent, url)

    async def _rate_limit(self, url: str) -> None:
        domain = urlparse(url).netloc
        now = time.monotonic()
        last = self._last_domain_hit.get(domain, 0.0)
        wait = 1.0 - (now - last)
        if wait > 0:
            await asyncio.sleep(wait)
        self._last_domain_hit[domain] = time.monotonic()

    async def fetch(self, url: str, timeout_ms: int | None = None) -> FetchResult:
        """Open a URL in headless Chromium (or fetch PDF via HTTP) and extract content."""
        start = time.monotonic()
        try:
            validated_url = validate_url(url, allow_private=self.allow_private)
        except SecurityError as exc:
            return FetchResult(
                url=url,
                final_url=url,
                status_code=0,
                content_type="",
                error=f"Security validation failed: {exc}",
            )

        if not await self._check_robots(validated_url):
            return FetchResult(
                url=validated_url,
                final_url=validated_url,
                status_code=403,
                content_type="",
                error="Blocked by site robots.txt policy.",
            )

        await self._rate_limit(validated_url)
        timeout = timeout_ms or self.settings.arc_browser_timeout_ms

        async with self._semaphore:
            # Check if URL is a direct PDF via HEAD or extension
            if validated_url.lower().split("?")[0].endswith(".pdf"):
                return await self._fetch_pdf(validated_url, timeout, start)

            return await self._fetch_with_playwright(validated_url, timeout, start)

    async def _fetch_pdf(self, url: str, timeout_ms: int, start: float) -> FetchResult:
        try:
            async with httpx.AsyncClient(
                timeout=timeout_ms / 1000.0,
                follow_redirects=True,
                headers={"User-Agent": self.settings.arc_user_agent},
            ) as client:
                resp = await client.get(url)
                elapsed = int((time.monotonic() - start) * 1000)
                if resp.status_code >= 400:
                    return FetchResult(
                        url=url,
                        final_url=str(resp.url),
                        status_code=resp.status_code,
                        content_type=resp.headers.get("content-type", ""),
                        is_pdf=True,
                        error=f"HTTP {resp.status_code}",
                        elapsed_ms=elapsed,
                    )
                pdf_data = extract_pdf_from_bytes(resp.content, source=str(resp.url))
                return FetchResult(
                    url=url,
                    final_url=str(resp.url),
                    status_code=resp.status_code,
                    content_type=resp.headers.get("content-type", "application/pdf"),
                    is_pdf=True,
                    pdf=pdf_data,
                    elapsed_ms=elapsed,
                )
        except Exception as exc:
            elapsed = int((time.monotonic() - start) * 1000)
            return FetchResult(
                url=url,
                final_url=url,
                status_code=0,
                content_type="application/pdf",
                is_pdf=True,
                error=str(exc),
                elapsed_ms=elapsed,
            )

    async def _fetch_with_playwright(self, url: str, timeout_ms: int, start: float) -> FetchResult:
        try:
            async with async_playwright() as pw:
                browser = await pw.chromium.launch(
                    headless=True,
                    args=[
                        "--no-sandbox",
                        "--disable-dev-shm-usage",
                        "--disable-gpu",
                        "--disable-extensions",
                        "--disable-background-networking",
                        "--mute-audio",
                    ],
                )
                try:
                    context = await browser.new_context(
                        user_agent=self.settings.arc_user_agent,
                        java_script_enabled=True,
                        ignore_https_errors=False,
                    )
                    page = await context.new_page()
                    # Block heavy media/fonts to save VPS bandwidth and RAM
                    await page.route(
                        "**/*",
                        lambda route: route.abort()
                        if route.request.resource_type in ("image", "media", "font")
                        else route.continue_(),
                    )
                    response = await page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
                    status = response.status if response else 0
                    ctype = (
                        response.headers.get("content-type", "") if response else ""
                    )
                    final_url = page.url

                    if "application/pdf" in ctype.lower():
                        await context.close()
                        await browser.close()
                        return await self._fetch_pdf(final_url, timeout_ms, start)

                    # Give JS a brief moment to settle without waiting forever on analytics
                    try:
                        await page.wait_for_load_state("networkidle", timeout=min(4000, timeout_ms))
                    except Exception:
                        pass

                    html = await page.content()
                    extracted = extract_html(html, final_url)
                    elapsed = int((time.monotonic() - start) * 1000)
                    return FetchResult(
                        url=url,
                        final_url=final_url,
                        status_code=status,
                        content_type=ctype,
                        is_pdf=False,
                        page=extracted,
                        elapsed_ms=elapsed,
                    )
                finally:
                    await browser.close()
        except Exception as exc:
            elapsed = int((time.monotonic() - start) * 1000)
            logger.warning("Playwright fetch failed for %s: %s", url, exc)
            return FetchResult(
                url=url,
                final_url=url,
                status_code=0,
                content_type="",
                error=str(exc),
                elapsed_ms=elapsed,
            )


def check_chromium_available() -> tuple[bool, str]:
    """Check whether Playwright and Chromium binary are installed."""
    import os
    from pathlib import Path

    try:
        from playwright.sync_api import sync_playwright

        try:
            asyncio.get_running_loop()
            in_loop = True
        except RuntimeError:
            in_loop = False

        if not in_loop:
            with sync_playwright() as p:
                exe = Path(p.chromium.executable_path)
                if exe.is_file():
                    return True, str(exe)
    except Exception as exc:
        return False, f"Playwright import failed: {exc}"

    cache_dirs = [
        Path(os.environ["PLAYWRIGHT_BROWSERS_PATH"])
        if os.environ.get("PLAYWRIGHT_BROWSERS_PATH")
        else None,
        Path.home() / ".cache" / "ms-playwright",
        Path("/opt/ms-playwright"),
    ]
    for d in cache_dirs:
        if d and d.exists():
            chromium_bins = (
                list(d.glob("chromium*/chrome-linux*/chrome"))
                + list(d.glob("chromium_headless_shell*/chrome-linux*/*headless*shell*"))
            )
            if chromium_bins:
                return True, str(chromium_bins[0])
    return False, "Chromium binary not found in Playwright browser paths"
