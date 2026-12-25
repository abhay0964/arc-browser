#!/usr/bin/env bash
# =============================================================================
# Arc Browser Uninstaller
# Never executed automatically. Removes virtualenv, CLI symlink, and optionally
# runtime directories (cache, logs, models, vendor). Preserves source code.
# =============================================================================
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "This will remove Arc Browser's virtual environment (.venv) and CLI symlink (~/.local/bin/arc)."
read -r -p "Continue? [y/N] " confirm
if [[ ! "$confirm" =~ ^[Yy]$ ]]; then
  echo "Aborted."
  exit 0
fi

rm -rf "${PROJECT_DIR}/.venv"
rm -f "${HOME}/.local/bin/arc"
echo "Removed .venv and ~/.local/bin/arc."

read -r -p "Also remove downloaded models, vendor/llama.cpp, cache, and logs? [y/N] " clean_data
if [[ "$clean_data" =~ ^[Yy]$ ]]; then
  rm -rf "${PROJECT_DIR}/vendor"
  rm -f "${PROJECT_DIR}/models/"*.gguf
  rm -f "${PROJECT_DIR}/cache/"*.db*
  rm -f "${PROJECT_DIR}/logs/"*.log*
  echo "Cleaned runtime data. Your .env and reports/ were preserved."
fi

echo "Uninstall complete."
