# Arc Browser CLI Reference

All commands support `--help` and most support `--json` for structured output.

## System & Health
- `arc status [--json]` — Quick overview of Chromium, LLM, search providers, and SQLite DB.
- `arc system health [--json] [--llm-test/--no-llm-test]` — Full hardware, OS, Python, Chromium, SQLite, search, and real CPU LLM inference check.

## Search & Research
- `arc search "<query>" [--limit 10] [--provider brave] [--json]`
- `arc deep-search "<query>" [--limit 10] [--json]`
- `arc research "<topic>" [--depth basic|deep] [--save/--no-save] [--format markdown|json|txt] [--json]`

## Browser & Extraction
- `arc open "<url>" [--json]` / `arc read "<url>" [--json]` — Render page in headless Chromium and display readable text.
- `arc extract "<url>" [--json/--text]` — Extract title, headings, links, tables, code blocks, and text.
- `arc summarize "<url>" [--json]` — Summarize a webpage using the local CPU LLM (with extractive fallback).
- `arc pdf "<url_or_path>" [--query "<term>"] [--json]` — Extract PDF metadata/pages and search within PDF text.

## Reports, Sources & Jobs
- `arc report <research-id> [--format markdown|json|txt] [--export <path>]`
- `arc sources <research-id> [--json]`
- `arc jobs [--limit 20] [--json]`

## Cache & LLM
- `arc cache stats [--json]`
- `arc cache clear [--include-pages] [--json]`
- `arc llm status [--json]`
- `arc llm test [--json]`

## Zyron Bridge
- `arc zyron --request '{"task":"deep_research","query":"...","depth":"deep"}'`
- `arc zyron --file request.json`
