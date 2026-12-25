# Arc Browser Installation & Verification Report

**Date**: 2026-12-25  
**Host**: Ubuntu 24.04.5 LTS (`x86_64`), 4 vCPUs (`Intel(R) Xeon(R) CPU @ 2.00GHz`), 15.64 GB RAM, 8.0 GB Swap, 82.26 GB free disk, Python 3.12.16, CPU-only (no GPU).

## 1. Automated Installer (`bash install.sh --yes`)
- **Status**: Passed (exit code 0)
- **Virtualenv**: `/home/antigravity/arc-browser/.venv`
- **Playwright + Chromium**: Installed (`/opt/ms-playwright/chromium-1260/chrome-linux64/chrome`)
- **CPU-Only `llama.cpp`**: Built `llama-cpp-python` with `-DGGML_CUDA=OFF`
- **GGUF Model**: `models/qwen2.5-1.5b-instruct-q4_k_m.gguf` (~1.1 GB) downloaded after disk/RAM check
- **SQLite DB**: Initialized at `cache/arc.db`
- **CLI Symlink**: `~/.local/bin/arc`

## 2. Test Suite (`pytest -v`)
- **Result**: **18 passed** in 4.28s
- **Coverage**:
  - URL validation, SSRF blocking, sanitization, system inspection
  - SQLite persistence, TTL cache, cache stats & clearing
  - HTML extraction (`trafilatura` + `beautifulsoup4`) & PDF extraction + search (`pymupdf`)
  - SearchManager concurrent multi-provider search, deduplication, and scoring
  - Local LLM JSON parsing, status, and 12-section Markdown/JSON/TXT report generation
  - Typer CLI JSON commands, `ZyronClient` validation/routing, and live headless Chromium navigation against a local HTTP server

## 3. Live Smoke Checks
- `arc system health`: All components `OK` (OS, CPU, RAM, Disk, Python, SQLite, Chromium, Search Providers, Local LLM CPU inference).
- `arc llm test`: **PASSED** (`1953 ms`, `backend=python`, output `'OK'`).
- `arc search "What is artificial intelligence?" --limit 3`: Returned live Wikipedia results (arXiv returned HTTP 429 rate-limit, handled gracefully as a warning).
- `arc research "How do AI agents work?" --depth basic`: Fetched 3 pages, generated and saved 12-section Markdown report.
- `arc zyron --request '{"task":"health"}'`: Returned valid JSON system/LLM/provider/storage payload.

## 4. Untested / Limitations
- Paid web search providers (`BRAVE_API_KEY`, `TAVILY_API_KEY`, `SERPER_API_KEY`, `SEARXNG_URL`) were not tested live because no API keys were provided; their adapters are unit-tested and ready for key configuration in `.env`.
- PDF OCR is not implemented (`ocr_supported: False`).
