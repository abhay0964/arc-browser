# Arc Browser

**CPU-Only VPS Research & Headless Browser Infrastructure**

Arc Browser is a lightweight, remote-first headless browser, search aggregator, PDF/HTML extractor, and local CPU-only AI research engine designed to run on an **8 GB RAM / 20 GB storage Linux VPS** with **no GPU** and controlled over SSH or programmatically via **Zyron**.

---

## Features

- **Headless Chromium (Playwright)**: Renders JavaScript pages, blocks heavy media/fonts to conserve RAM, respects `robots.txt` and per-domain rate limits, and extracts clean text, headings, links, tables, and code blocks via `trafilatura` and `beautifulsoup4`.
- **CPU-Only Local LLM (`llama.cpp`)**: Automatically selects a small quantized GGUF model (e.g., `Qwen2.5-1.5B-Instruct-Q4_K_M` or `Qwen2.5-0.5B-Instruct-Q4_K_M` based on actual RAM/disk), limits CPU threads, loads on demand, and unloads after inference. Zero CUDA/GPU dependencies.
- **Modular Search Providers**: Concurrent search across Brave Search, Tavily, Serper, SearXNG, plus built-in no-key Wikipedia and arXiv APIs, with URL normalization, deduplication, and relevance scoring.
- **Basic & Deep Research Pipeline**: Breaks topics into subtopics, expands queries, fetches & deduplicates independent sources, distinguishes **verified**, **single-source**, **conflicting**, **unverified**, and **missing** claims, and generates 12-section reports in Markdown, JSON, and TXT.
- **PDF Research**: Memory-efficient page-wise text & metadata extraction and in-PDF search using PyMuPDF (`fitz`). *(Note: OCR is not implemented.)*
- **SQLite Storage & TTL Cache**: Lightweight WAL-mode SQLite persistence with bounded page storage and cache expiration.
- **Two Interfaces**:
  1. **Human SSH CLI** (`arc ...`) built with Typer & Rich.
  2. **Zyron AI Integration** (`arc.zyron.ZyronClient` Python SDK + `arc zyron --request '{...}'` JSON interface).

---

## Quick Start (VPS via SSH)

```bash
git clone https://github.com/abhay0964/arc-browser.git
cd arc-browser
bash install.sh
```

For non-interactive installation (auto-confirms model download):
```bash
bash install.sh --yes
```

To skip local LLM installation on very small VPS instances:
```bash
bash install.sh --skip-llm
```

Ensure `~/.local/bin` is in your `PATH`:

```bash
echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/.bashrc
source ~/.bashrc
```

Verify installation and run commands:

```bash
arc system health
arc llm status
arc llm test
arc search "What is artificial intelligence?" --limit 5
arc deep-search "How do modern AI agents work?"
arc research "How do AI agents work?" --depth deep
arc open "https://example.com"
arc extract "https://example.com"
arc summarize "https://example.com"
arc pdf "/path/to/document.pdf" --query "architecture"
arc jobs
arc cache stats
```

---

## Configuration (`.env`)

`install.sh` creates `.env` from `.env.example` without overwriting existing files.
To enable general web search, add at least one API key in `.env`:

- `BRAVE_API_KEY` — Brave Search API
- `TAVILY_API_KEY` — Tavily Search API
- `SERPER_API_KEY` — Serper Google Search API
- `SEARXNG_URL` — Self-hosted SearXNG instance URL

Without paid API keys, Arc Browser still starts and supports built-in Wikipedia and arXiv search, direct URL reading/extraction, PDF analysis, and local LLM inference.

---

## Documentation

- [CLI Reference](docs/CLI.md)
- [Zyron AI Integration](docs/ZYRON.md)
- [VPS Compatibility & Resource Report](docs/VPS_RESOURCE_REPORT.md)
- [Troubleshooting Guide](docs/TROUBLESHOOTING.md)

---

## Security

- No hardcoded secrets; `.env`, `models/*.gguf`, `cache/`, `logs/`, and `.venv/` are excluded via `.gitignore`.
- Strict HTTP/HTTPS URL validation with SSRF protection against loopback/private/link-local addresses.
- Untrusted webpage content is sanitized and isolated from system instructions.
- No public HTTP port is exposed by default; SSH and local Python/CLI invocation are used.
- Does not bypass CAPTCHAs, paywalls, or authentication walls.

---

## License

MIT License — see [LICENSE](LICENSE).
