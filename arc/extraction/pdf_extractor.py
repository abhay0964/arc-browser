"""Memory-efficient PDF extraction using PyMuPDF (fitz).

Note: OCR is NOT implemented. Only embedded text in PDFs is extracted.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import pymupdf as fitz

from arc.utils.config import get_settings


@dataclass
class PdfPageContent:
    page_number: int
    text: str


@dataclass
class ExtractedPdf:
    source: str
    title: str = ""
    author: str = ""
    subject: str = ""
    total_pages: int = 0
    extracted_pages: int = 0
    ocr_supported: bool = False
    pages: list[PdfPageContent] = field(default_factory=list)
    full_text: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def search(self, query: str, max_hits: int = 20) -> list[dict[str, Any]]:
        """Search for query terms within extracted PDF pages and return page numbers + snippets."""
        if not query.strip():
            return []
        pattern = re.compile(re.escape(query.strip()), re.IGNORECASE)
        hits: list[dict[str, Any]] = []
        for page in self.pages:
            for match in pattern.finditer(page.text):
                start = max(0, match.start() - 100)
                end = min(len(page.text), match.end() + 140)
                snippet = page.text[start:end].replace("\n", " ").strip()
                hits.append({"page_number": page.page_number, "snippet": snippet})
                if len(hits) >= max_hits:
                    return hits
        return hits


def extract_pdf_from_bytes(
    data: bytes,
    source: str = "memory.pdf",
    max_pages: int | None = None,
    max_chars: int | None = None,
) -> ExtractedPdf:
    """Extract metadata and page-wise text from PDF bytes."""
    settings = get_settings()
    page_limit = max_pages or settings.arc_max_pdf_pages
    char_limit = max_chars or settings.arc_max_page_content_chars

    doc = fitz.open(stream=data, filetype="pdf")
    try:
        meta = doc.metadata or {}
        total_pages = len(doc)
        pages_to_read = min(total_pages, page_limit)
        pages: list[PdfPageContent] = []
        accumulated: list[str] = []
        total_chars = 0

        for idx in range(pages_to_read):
            page = doc[idx]
            text = (page.get_text("text") or "").strip()
            pages.append(PdfPageContent(page_number=idx + 1, text=text))
            if total_chars < char_limit and text:
                remaining = char_limit - total_chars
                chunk = text[:remaining]
                accumulated.append(f"[Page {idx + 1}]\n{chunk}")
                total_chars += len(chunk)

        return ExtractedPdf(
            source=source,
            title=(meta.get("title") or "").strip(),
            author=(meta.get("author") or "").strip(),
            subject=(meta.get("subject") or "").strip(),
            total_pages=total_pages,
            extracted_pages=pages_to_read,
            ocr_supported=False,
            pages=pages,
            full_text="\n\n".join(accumulated),
            metadata={k: v for k, v in meta.items() if v},
        )
    finally:
        doc.close()


def extract_pdf_from_file(
    path: Path | str,
    max_pages: int | None = None,
    max_chars: int | None = None,
) -> ExtractedPdf:
    """Extract metadata and page-wise text from a local PDF file."""
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"PDF file not found: {p}")
    return extract_pdf_from_bytes(
        p.read_bytes(), source=str(p), max_pages=max_pages, max_chars=max_chars
    )
