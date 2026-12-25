# Troubleshooting Guide

## 1. `arc: command not found`
Ensure `~/.local/bin` is in your `PATH`:
```bash
export PATH="$HOME/.local/bin:$PATH"
```
Or run directly via `.venv/bin/arc`.

## 2. Chromium fails to launch
Install missing OS shared libraries:
```bash
sudo .venv/bin/playwright install-deps chromium
```

## 3. Search returns only Wikipedia / arXiv results
No web search API key is configured in `.env`. Add `BRAVE_API_KEY`, `TAVILY_API_KEY`, `SERPER_API_KEY`, or `SEARXNG_URL` to `.env`.

## 4. `arc llm test` fails or is slow
- Check `arc llm status`.
- Reduce `ARC_LLM_N_CTX=1024` or `ARC_LLM_N_THREADS=2` in `.env`.
- Increase `ARC_LLM_TIMEOUT_SEC=120` on slower CPUs.
- If RAM is < 4 GB, use `Qwen2.5-0.5B-Instruct-Q4_K_M` or set `ARC_LLM_ENABLED=false`.
