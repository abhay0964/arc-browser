# Zyron AI Integration Guide

Arc Browser provides a local, process-based Python SDK (`arc.zyron.ZyronClient`) and a JSON CLI bridge (`arc zyron`) so Zyron can invoke search, browser extraction, PDF analysis, and deep research without parsing terminal tables.

## Python SDK Usage

```python
from arc.zyron import ZyronClient

arc = ZyronClient()
response = arc.handle_json({
    "task": "deep_research",
    "query": "How does computer vision work?",
    "depth": "deep",
    "output": "json",
})
print(response["status"], response["summary"])
```

## CLI JSON Bridge (Subprocess)

```bash
arc zyron --request '{"task": "search", "query": "Python asyncio", "limit": 5}'
```

## Supported Tasks

| Task | Required Fields | Optional Fields |
|---|---|---|
| `health` | — | — |
| `search` | `query` | `limit` |
| `deep_search` | `query` | `limit` |
| `research` | `query` | `depth` (`basic`\|`deep`) |
| `deep_research` | `query` | — |
| `extract_page` | `url` | — |
| `extract_pdf` | `path` or `url` | `query` |
| `research_status` | `research_id` | — |
| `get_report` | `research_id` | `format` (`markdown`\|`json`\|`txt`) |
| `get_sources` | `research_id` | — |
