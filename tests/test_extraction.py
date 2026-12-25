"""Tests for HTML and PDF extraction."""

import pymupdf as fitz

from arc.extraction.html_extractor import extract_html
from arc.extraction.pdf_extractor import extract_pdf_from_bytes


def test_html_extraction():
    html = """
    <html>
      <head>
        <title>Arc Test Page</title>
        <meta name="description" content="A test page">
      </head>
      <body>
        <h1>Main Heading</h1>
        <p>Arc Browser is a CPU-only headless research engine designed for Linux VPS.</p>
        <h2>Code Example</h2>
        <pre>print("hello arc")</pre>
        <table>
          <tr><th>Name</th><th>Value</th></tr>
          <tr><td>RAM</td><td>8GB</td></tr>
        </table>
        <a href="/docs">Documentation</a>
      </body>
    </html>
    """
    page = extract_html(html, "https://example.com/")
    assert page.title == "Arc Test Page"
    assert page.description == "A test page"
    assert any(h["text"] == "Main Heading" for h in page.headings)
    assert any("hello arc" in cb for cb in page.code_blocks)
    assert len(page.tables) == 1
    assert any(l["url"] == "https://example.com/docs" for l in page.links)


def test_pdf_extraction_and_search():
    doc = fitz.open()
    p1 = doc.new_page()
    p1.insert_text((72, 72), "Page one introduces Arc Browser CPU-only inference.")
    p2 = doc.new_page()
    p2.insert_text((72, 72), "Page two discusses SQLite caching and Playwright.")
    pdf_bytes = doc.tobytes()
    doc.close()

    extracted = extract_pdf_from_bytes(pdf_bytes, source="unit_test.pdf")
    assert extracted.total_pages == 2
    assert extracted.extracted_pages == 2
    assert extracted.ocr_supported is False
    hits = extracted.search("SQLite")
    assert len(hits) == 1
    assert hits[0]["page_number"] == 2
