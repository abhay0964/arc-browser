"""HTML content and structured element extraction using BeautifulSoup and Trafilatura."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any
from urllib.parse import urljoin

import trafilatura
from bs4 import BeautifulSoup

from arc.utils.config import get_settings


@dataclass
class ExtractedPage:
    url: str
    title: str = ""
    description: str = ""
    author: str = ""
    published_date: str = ""
    text: str = ""
    headings: list[dict[str, str]] = field(default_factory=list)
    links: list[dict[str, str]] = field(default_factory=list)
    tables: list[list[list[str]]] = field(default_factory=list)
    code_blocks: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def extract_html(html: str, url: str, max_chars: int | None = None) -> ExtractedPage:
    """Extract readable text, metadata, headings, links, tables, and code blocks from HTML."""
    limit = max_chars or get_settings().arc_max_page_content_chars
    soup = BeautifulSoup(html or "", "lxml")

    # Title
    title = ""
    if soup.title and soup.title.string:
        title = soup.title.string.strip()
    og_title = soup.find("meta", property="og:title")
    if not title and og_title and og_title.get("content"):
        title = str(og_title["content"]).strip()

    # Meta description & author
    description = ""
    desc_tag = soup.find("meta", attrs={"name": "description"}) or soup.find(
        "meta", property="og:description"
    )
    if desc_tag and desc_tag.get("content"):
        description = str(desc_tag["content"]).strip()

    author = ""
    author_tag = soup.find("meta", attrs={"name": "author"})
    if author_tag and author_tag.get("content"):
        author = str(author_tag["content"]).strip()

    # Headings
    headings: list[dict[str, str]] = []
    for tag in soup.find_all(["h1", "h2", "h3", "h4"]):
        txt = tag.get_text(" ", strip=True)
        if txt:
            headings.append({"level": tag.name, "text": txt[:300]})
        if len(headings) >= 100:
            break

    # Links
    links: list[dict[str, str]] = []
    seen_hrefs: set[str] = set()
    for a in soup.find_all("a", href=True):
        href = urljoin(url, str(a["href"]).strip())
        if href.startswith(("http://", "https://")) and href not in seen_hrefs:
            seen_hrefs.add(href)
            links.append({"url": href, "text": a.get_text(" ", strip=True)[:200]})
        if len(links) >= 200:
            break

    # Tables (bounded)
    tables: list[list[list[str]]] = []
    for table in soup.find_all("table")[:10]:
        rows: list[list[str]] = []
        for tr in table.find_all("tr")[:50]:
            cells = [td.get_text(" ", strip=True)[:200] for td in tr.find_all(["th", "td"])]
            if cells:
                rows.append(cells)
        if rows:
            tables.append(rows)

    # Code blocks (bounded)
    code_blocks: list[str] = []
    for pre in soup.find_all("pre")[:25]:
        code_txt = pre.get_text("\n", strip=True)
        if code_txt:
            code_blocks.append(code_txt[:4000])

    # Main readable text via trafilatura, fallback to BeautifulSoup
    main_text = ""
    try:
        extracted = trafilatura.extract(
            html,
            url=url,
            include_comments=False,
            include_tables=True,
            no_fallback=False,
        )
        if extracted:
            main_text = extracted.strip()
    except Exception:
        main_text = ""

    if not main_text:
        for tag in soup(["script", "style", "noscript", "svg", "header", "footer", "nav"]):
            tag.decompose()
        main_text = soup.get_text("\n", strip=True)

    main_text = main_text[:limit]

    return ExtractedPage(
        url=url,
        title=title,
        description=description,
        author=author,
        text=main_text,
        headings=headings,
        links=links,
        tables=tables,
        code_blocks=code_blocks,
        metadata={
            "char_count": len(main_text),
            "heading_count": len(headings),
            "link_count": len(links),
            "table_count": len(tables),
            "code_block_count": len(code_blocks),
        },
    )
