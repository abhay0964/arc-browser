# VPS Compatibility & Resource Report

## Target Hardware Profile
- **RAM**: 8 GB (minimum 2 GB for `0.5B` model or `--skip-llm`; 4+ GB recommended for `1.5B` Q4_K_M + Chromium)
- **Storage**: 20 GB total (installer checks free space and reserves at least 2 GB for OS/VPS operation)
- **GPU**: None required (strictly CPU-only; `n_gpu_layers=0`, `-DGGML_CUDA=OFF`)
- **OS**: Ubuntu 22.04/24.04, Debian 12+, Fedora/RHEL/Rocky 9+, Arch Linux
- **Python**: 3.11+ (verified on Python 3.12.16)

## Resource Budget (8 GB RAM / 20 GB Disk)

| Component | Disk Footprint | Peak RAM |
|---|---|---|
| Python `.venv` + dependencies | ~350 MB | ~80 MB |
| Playwright Headless Chromium | ~450 MB | ~250–450 MB (per active page) |
| `llama.cpp` + `Qwen2.5-1.5B-Instruct-Q4_K_M` | ~1.15 GB | ~1.3–1.6 GB (unloaded after use) |
| SQLite DB + bounded cache | <512 MB (configurable) | <30 MB |
| **Total Typical Footprint** | **~2.5 GB** | **~2.2 GB peak** |
