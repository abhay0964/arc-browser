#!/usr/bin/env bash
# =============================================================================
# Arc Browser Installer (CPU-Only Linux VPS)
# Idempotent setup for Python 3.11+, Playwright/Chromium, CPU-only llama.cpp,
# GGUF model selection, SQLite database, and Arc CLI + Zyron interface.
# =============================================================================
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_DIR="${PROJECT_DIR}/.venv"
MODELS_DIR="${PROJECT_DIR}/models"
SKIP_LLM=false
AUTO_YES=false

for arg in "$@"; do
  case "$arg" in
    --skip-llm) SKIP_LLM=true ;;
    --yes|-y|--non-interactive) AUTO_YES=true ;;
    --help|-h)
      echo "Usage: bash install.sh [--skip-llm] [--yes]"
      echo "  --skip-llm   Skip llama.cpp and GGUF model installation"
      echo "  --yes, -y    Non-interactive mode (accept defaults and model download)"
      exit 0
      ;;
    *)
      echo "Unknown option: $arg"
      exit 1
      ;;
  esac
done

log()  { printf "\033[1;34m[arc-install]\033[0m %s\n" "$*"; }
ok()   { printf "\033[1;32m[ok]\033[0m %s\n" "$*"; }
warn() { printf "\033[1;33m[warn]\033[0m %s\n" "$*"; }
err()  { printf "\033[1;31m[error]\033[0m %s\n" "$*" >&2; }

SUDO=""
if [ "$(id -u)" -ne 0 ]; then
  if command -v sudo >/dev/null 2>&1; then
    SUDO="sudo"
  else
    warn "Not running as root and 'sudo' is unavailable. System package installation may fail if packages are missing."
  fi
fi

# 1. Detect Linux distribution
if [ ! -f /etc/os-release ]; then
  err "Unsupported OS: /etc/os-release not found. Arc Browser requires a supported Linux distribution."
  exit 1
fi
# shellcheck disable=SC1091
. /etc/os-release
DISTRO_ID="${ID:-unknown}"
DISTRO_LIKE="${ID_LIKE:-}"
log "Step 1/20: Detected Linux distribution: ${PRETTY_NAME:-$DISTRO_ID}"

PKG_MGR=""
if [[ "$DISTRO_ID" == "ubuntu" || "$DISTRO_ID" == "debian" || "$DISTRO_LIKE" == *"debian"* ]]; then
  PKG_MGR="apt"
elif [[ "$DISTRO_ID" == "fedora" || "$DISTRO_ID" == "rhel" || "$DISTRO_ID" == "rocky" || "$DISTRO_ID" == "almalinux" || "$DISTRO_LIKE" == *"rhel"* || "$DISTRO_LIKE" == *"fedora"* ]]; then
  PKG_MGR="dnf"
elif [[ "$DISTRO_ID" == "arch" || "$DISTRO_LIKE" == *"arch"* ]]; then
  PKG_MGR="pacman"
else
  err "Unsupported Linux distribution '${DISTRO_ID}'."
  err "Supported: Ubuntu/Debian (apt), Fedora/RHEL/Rocky/Alma (dnf), Arch (pacman)."
  err "Please install Python 3.11+, git, curl, cmake, gcc/g++, sqlite3, and Chromium dependencies manually."
  exit 1
fi

# 2. Detect CPU architecture and cores
ARCH="$(uname -m)"
CPU_CORES="$(nproc 2>/dev/null || echo 1)"
log "Step 2/20: CPU architecture=${ARCH}, cores=${CPU_CORES} (CPU-only mode, no GPU/CUDA)"

# 3. Check RAM, swap, and available disk space
RAM_TOTAL_MB="$(awk '/MemTotal/ {print int($2/1024)}' /proc/meminfo 2>/dev/null || echo 0)"
RAM_AVAIL_MB="$(awk '/MemAvailable/ {print int($2/1024)}' /proc/meminfo 2>/dev/null || echo 0)"
SWAP_TOTAL_MB="$(awk '/SwapTotal/ {print int($2/1024)}' /proc/meminfo 2>/dev/null || echo 0)"
DISK_AVAIL_MB="$(df -Pm "$PROJECT_DIR" | awk 'NR==2 {print $4}')"
log "Step 3/20: RAM=${RAM_AVAIL_MB}/${RAM_TOTAL_MB} MB free, Swap=${SWAP_TOTAL_MB} MB, Disk free=${DISK_AVAIL_MB} MB"

if [ "$DISK_AVAIL_MB" -lt 1500 ]; then
  err "Insufficient free disk space (${DISK_AVAIL_MB} MB). At least 1500 MB is required to install Arc Browser safely."
  exit 1
fi

# 4 & 5. Check Python 3.11+ and install missing system dependencies
log "Step 4-5/20: Checking Python 3.11+ and system dependencies..."
install_sys_deps() {
  case "$PKG_MGR" in
    apt)
      log "Root/sudo may be required to install missing apt packages (git, curl, build-essential, cmake, python3-venv, sqlite3)."
      $SUDO apt-get update -qq
      $SUDO apt-get install -y -qq git curl build-essential cmake pkg-config python3 python3-venv python3-pip sqlite3 libgomp1
      ;;
    dnf)
      log "Root/sudo may be required to install missing dnf packages."
      $SUDO dnf install -y -q git curl gcc gcc-c++ make cmake python3 python3-pip sqlite
      ;;
    pacman)
      log "Root/sudo may be required to install missing pacman packages."
      $SUDO pacman -Sy --noconfirm --needed git curl base-devel cmake python python-pip sqlite
      ;;
  esac
}

NEED_SYS_INSTALL=false
for cmd in git curl cmake gcc g++ python3; do
  if ! command -v "$cmd" >/dev/null 2>&1; then
    NEED_SYS_INSTALL=true
    break
  fi
done
if ! python3 -c "import venv, ensurepip" >/dev/null 2>&1; then
  NEED_SYS_INSTALL=true
fi

if [ "$NEED_SYS_INSTALL" = true ]; then
  install_sys_deps
else
  ok "Core system build tools and python3 venv are already present."
fi

PY_VER="$(python3 -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')"
PY_OK="$(python3 -c 'import sys; print(int(sys.version_info >= (3, 11)))')"
if [ "$PY_OK" -ne 1 ]; then
  err "Python 3.11+ is required, but found Python ${PY_VER}."
  exit 1
fi
ok "Python ${PY_VER} verified."

# 6. Dedicated project directory
log "Step 6/20: Using project directory ${PROJECT_DIR}"
cd "$PROJECT_DIR"

# 7. Create Python virtual environment (idempotent)
log "Step 7/20: Setting up Python virtual environment at ${VENV_DIR}"
if [ ! -d "$VENV_DIR" ]; then
  python3 -m venv "$VENV_DIR"
fi
# shellcheck disable=SC1091
source "${VENV_DIR}/bin/activate"
pip install --upgrade pip wheel setuptools -q

# 8. Install Python dependencies
log "Step 8/20: Installing Python dependencies..."
pip install -r "${PROJECT_DIR}/requirements.txt" -q
pip install -e "${PROJECT_DIR}" --no-deps -q
ok "Python dependencies installed."

# 9 & 10. Install Playwright and headless Chromium
log "Step 9-10/20: Installing Playwright and headless Chromium..."
playwright install chromium
if [ -n "$SUDO" ] || [ "$(id -u)" -eq 0 ]; then
  log "Installing Chromium OS libraries (requires sudo/root)..."
  $SUDO "${VENV_DIR}/bin/playwright" install-deps chromium || warn "playwright install-deps returned non-zero; verify Chromium launches."
else
  warn "Skipping 'playwright install-deps chromium' because sudo/root is unavailable."
fi
ok "Playwright + headless Chromium configured."

# 11. Install CPU-only llama.cpp setup
LLM_READY=false
if [ "$SKIP_LLM" = true ]; then
  warn "Step 11-12/20: Skipping local LLM installation (--skip-llm)."
else
  log "Step 11/20: Installing CPU-only llama.cpp (no CUDA/GPU)..."
  if CMAKE_ARGS="-DGGML_CUDA=OFF" FORCE_CMAKE=1 pip install "llama-cpp-python>=0.2.80" --no-cache-dir -q 2>/dev/null; then
    ok "Installed CPU-only llama-cpp-python."
    LLM_READY=true
  else
    warn "llama-cpp-python wheel/build failed; attempting to build CPU-only llama-cli from llama.cpp..."
    LLAMA_DIR="${PROJECT_DIR}/vendor/llama.cpp"
    mkdir -p "${PROJECT_DIR}/vendor"
    if [ ! -d "$LLAMA_DIR" ]; then
      git clone --depth 1 https://github.com/ggerganov/llama.cpp.git "$LLAMA_DIR"
    fi
    cmake -B "${LLAMA_DIR}/build" -S "$LLAMA_DIR" -DGGML_CUDA=OFF -DLLAMA_CURL=OFF
    cmake --build "${LLAMA_DIR}/build" --target llama-cli -j "$(nproc 2>/dev/null || echo 2)"
    if [ -x "${LLAMA_DIR}/build/bin/llama-cli" ]; then
      ok "Built CPU-only llama-cli."
      LLM_READY=true
    else
      warn "Could not build llama-cli. Local LLM will remain optional."
    fi
  fi

  # 12. Select and download one suitable GGUF model after checking disk & RAM
  log "Step 12/20: Selecting compatible GGUF model..."
  EXISTING_GGUF="$(find "$MODELS_DIR" -maxdepth 1 -name '*.gguf' -size +1M 2>/dev/null | head -n 1 || true)"
  if [ -n "$EXISTING_GGUF" ]; then
    ok "Existing GGUF model found: ${EXISTING_GGUF} (skipping download)."
  else
    MODEL_NAME=""
    MODEL_URL=""
    MODEL_FILE=""
    # Reserve at least 2000 MB free disk after model download
    if [ "$RAM_TOTAL_MB" -ge 3800 ] && [ "$DISK_AVAIL_MB" -ge 4000 ]; then
      MODEL_NAME="Qwen2.5-1.5B-Instruct Q4_K_M (~1.1 GB)"
      MODEL_FILE="qwen2.5-1.5b-instruct-q4_k_m.gguf"
      MODEL_URL="https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/main/qwen2.5-1.5b-instruct-q4_k_m.gguf"
    elif [ "$RAM_TOTAL_MB" -ge 1800 ] && [ "$DISK_AVAIL_MB" -ge 2500 ]; then
      MODEL_NAME="Qwen2.5-0.5B-Instruct Q4_K_M (~400 MB)"
      MODEL_FILE="qwen2.5-0.5b-instruct-q4_k_m.gguf"
      MODEL_URL="https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/resolve/main/qwen2.5-0.5b-instruct-q4_k_m.gguf"
    else
      warn "Insufficient RAM (${RAM_TOTAL_MB} MB) or free disk (${DISK_AVAIL_MB} MB) to safely download a GGUF model."
      warn "Skipping model download. You can still use Arc Browser without local LLM or add a GGUF model later."
    fi

    if [ -n "$MODEL_URL" ]; then
      DO_DOWNLOAD=false
      if [ "$AUTO_YES" = true ]; then
        DO_DOWNLOAD=true
      else
        read -r -p "Download ${MODEL_NAME} into ${MODELS_DIR}? [Y/n] " reply
        reply="${reply:-Y}"
        if [[ "$reply" =~ ^[Yy]$ ]]; then
          DO_DOWNLOAD=true
        fi
      fi

      if [ "$DO_DOWNLOAD" = true ]; then
        mkdir -p "$MODELS_DIR"
        TMP_MODEL="${MODELS_DIR}/${MODEL_FILE}.part"
        log "Downloading ${MODEL_NAME}..."
        if curl -fL --progress-bar "$MODEL_URL" -o "$TMP_MODEL"; then
          mv "$TMP_MODEL" "${MODELS_DIR}/${MODEL_FILE}"
          ok "Downloaded ${MODEL_FILE}."
        else
          rm -f "$TMP_MODEL"
          warn "Model download failed. You can retry later or place a .gguf file in ${MODELS_DIR}."
        fi
      else
        warn "Skipped model download by user choice."
      fi
    fi
  fi
fi

# 13. Configure .env without overwriting existing user configuration
log "Step 13/20: Configuring environment..."
if [ ! -f "${PROJECT_DIR}/.env" ]; then
  cp "${PROJECT_DIR}/.env.example" "${PROJECT_DIR}/.env"
  REC_THREADS=$(( CPU_CORES > 2 ? CPU_CORES / 2 : CPU_CORES ))
  [ "$REC_THREADS" -gt 4 ] && REC_THREADS=4
  sed -i "s|^ARC_LLM_N_THREADS=.*|ARC_LLM_N_THREADS=${REC_THREADS}|" "${PROJECT_DIR}/.env"
  ok "Created .env from .env.example (n_threads=${REC_THREADS})."
else
  ok "Existing .env preserved."
fi

# 14 & 15. Create directories and initialize SQLite database
log "Step 14-15/20: Initializing directories and SQLite database..."
mkdir -p "${PROJECT_DIR}"/{cache,logs,reports,models}
python -c "from arc.storage.db import ArcStorage; ArcStorage().init_db()"
ok "SQLite database initialized."

# 16. Configure Arc CLI command
log "Step 16/20: Configuring 'arc' CLI command..."
mkdir -p "${HOME}/.local/bin"
ln -sf "${VENV_DIR}/bin/arc" "${HOME}/.local/bin/arc"
ok "Linked 'arc' to ${HOME}/.local/bin/arc"

# 17. Verify Zyron integration interface
log "Step 17/20: Verifying Zyron Python integration..."
python -c "from arc.zyron import ZyronClient; c = ZyronClient(); print('ZyronClient OK')"
ok "Zyron interface verified."

# 18 & 19. Run health check and smoke tests
log "Step 18-19/20: Running system health check and smoke tests..."
"${VENV_DIR}/bin/arc" system health --no-llm-test || true
if [ "$LLM_READY" = true ] && find "$MODELS_DIR" -maxdepth 1 -name '*.gguf' -size +1M 2>/dev/null | grep -q .; then
  log "Running CPU-only LLM inference smoke test..."
  "${VENV_DIR}/bin/arc" llm test || warn "LLM smoke test failed; check 'arc llm status'."
fi

# 20. Summary
echo ""
echo "============================================================================="
echo " Arc Browser Installation Complete"
echo "============================================================================="
echo " Project Directory : ${PROJECT_DIR}"
echo " Virtualenv        : ${VENV_DIR}"
echo " CLI Command       : ${HOME}/.local/bin/arc"
echo " Config File       : ${PROJECT_DIR}/.env"
echo ""
echo " Ensure ${HOME}/.local/bin is in your PATH:"
echo "   export PATH=\"\$HOME/.local/bin:\$PATH\""
echo ""
echo " Add search API keys (BRAVE_API_KEY, TAVILY_API_KEY, SERPER_API_KEY, or"
echo " SEARXNG_URL) to ${PROJECT_DIR}/.env for full web search."
echo ""
echo " Next commands:"
echo "   arc system health"
echo "   arc llm test"
echo "   arc search \"What is artificial intelligence?\""
echo "   arc research \"How do AI agents work?\" --depth deep"
echo "============================================================================="
