#!/usr/bin/env bash
# Interactive Setup Script for IO Dev Agent Studio (v1.2.0) on Linux & Raspberry Pi
set -euo pipefail

APP_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "${APP_DIR}"

echo "================================================================"
echo "     IO DEV AGENT STUDIO (v1.2.0) — LINUX / RPi SETUP"
echo "================================================================"
echo ""

# 1. Check Python 3.9+ & curl
install_pkg_hint() {
  if command -v apt >/dev/null 2>&1; then
    echo "  sudo apt update && sudo apt install -y python3 git curl ca-certificates xdg-utils"
  elif command -v dnf >/dev/null 2>&1; then
    echo "  sudo dnf install -y python3 git curl ca-certificates xdg-utils"
  elif command -v pacman >/dev/null 2>&1; then
    echo "  sudo pacman -S --needed python git curl ca-certificates xdg-utils"
  elif command -v zypper >/dev/null 2>&1; then
    echo "  sudo zypper install -y python3 git curl ca-certificates xdg-utils"
  else
    echo "  Install python3 (>=3.9), git, curl, ca-certificates, and xdg-utils via your package manager."
  fi
}

if ! command -v python3 >/dev/null 2>&1; then
  echo "[!] Python 3 was not found. Install prerequisites with:"
  install_pkg_hint
  exit 1
fi

PY_OK="$(python3 -c 'import sys; print(1 if sys.version_info >= (3, 9) else 0)')"
if [ "${PY_OK}" != "1" ]; then
  echo "[!] Python 3.9 or newer is required (found: $(python3 --version))."
  install_pkg_hint
  exit 1
fi
echo "[OK] $(python3 --version) detected (zero pip packages required)."

# 2. Ensure launcher scripts are executable
chmod +x "${APP_DIR}/start_linux.sh" "${APP_DIR}/install_linux_desktop.sh" "${APP_DIR}/run_gui.sh" "${APP_DIR}/io_agent.sh" 2>/dev/null || true

# 3. Optional Linux App Menu shortcut
echo ""
read -r -p "Add 'IO Dev Agent' to your Linux Applications menu? [Y/n] " inst_menu
if [[ ! "${inst_menu:-Y}" =~ ^[Nn]$ ]]; then
  ./install_linux_desktop.sh
fi

# 4. Optional Local AI (Ollama) Setup
echo ""
echo "----------------------------------------------------------------"
echo "  OPTIONAL: Local AI via Ollama (Runs beside Internet)"
echo "----------------------------------------------------------------"
echo "IO Dev Agent already works using Dev/ cache + Internet datasheets."
echo "Adding Local Ollama lets you also synthesize pinouts for rare"
echo "components offline/free, and you can toggle it ON/OFF anytime on"
echo "the main page."
echo ""
read -r -p "Do you want to install/configure Local Ollama AI? [y/N] " use_ai

USE_OLLAMA="false"
SELECTED_MODEL=""

if [[ "${use_ai:-N}" =~ ^[Yy]$ ]]; then
  USE_OLLAMA="true"
  if ! command -v ollama >/dev/null 2>&1; then
    if ! command -v curl >/dev/null 2>&1; then
      echo "[!] 'curl' is required to install Ollama. Install it first:"
      install_pkg_hint
      exit 1
    fi
    echo "[*] Installing Ollama via official Linux installer..."
    curl -fsSL https://ollama.com/install.sh | sh
  else
    echo "[OK] Ollama already installed: $(ollama --version 2>/dev/null || echo ok)"
  fi

  # Start Ollama server if not already listening on 127.0.0.1:11434
  if ! curl -sf http://127.0.0.1:11434/api/tags >/dev/null 2>&1; then
    echo "[*] Starting local Ollama server (127.0.0.1:11434)..."
    nohup ollama serve >"${APP_DIR}/ollama.log" 2>&1 &
    for _ in 1 2 3 4 5 6 7 8; do
      curl -sf http://127.0.0.1:11434/api/tags >/dev/null 2>&1 && break
      sleep 1
    done
  fi

  echo ""
  echo "Choose a suitable local LLM model for your Linux PC / Raspberry Pi:"
  echo "  1) llama3.2:3b         (~2.0 GB) — Recommended (Fast, 8-16 GB RAM, laptops & RPi 5)"
  echo "  2) qwen2.5-coder:3b    (~1.9 GB) — Lightweight Coding & Electronics (8 GB RAM)"
  echo "  3) qwen2.5-coder:7b    (~4.7 GB) — Best Quality for Electronics/Code (16 GB+ RAM / GPU)"
  echo "  4) Both llama3.2:3b + qwen2.5-coder:7b (~6.7 GB) — Fast daily + Smart coding"
  echo "  5) Skip download (keep models already installed in Ollama)"
  echo ""
  read -r -p "Select option [1-5] (default 1): " mchoice
  case "${mchoice:-1}" in
    1)
      ollama pull llama3.2:3b
      SELECTED_MODEL="llama3.2:3b"
      ;;
    2)
      ollama pull qwen2.5-coder:3b
      SELECTED_MODEL="qwen2.5-coder:3b"
      ;;
    3)
      ollama pull qwen2.5-coder:7b
      SELECTED_MODEL="qwen2.5-coder:7b"
      ;;
    4)
      ollama pull llama3.2:3b
      ollama pull qwen2.5-coder:7b
      SELECTED_MODEL="llama3.2:3b"
      ;;
    5)
      echo "[*] Keeping existing Ollama models."
      ;;
    *)
      echo "[*] Invalid choice — skipping model download."
      ;;
  esac
fi

# Save local AI setting for IO Dev Agent
python3 - "${USE_OLLAMA}" "${SELECTED_MODEL}" << 'PYEOF'
import sys
from io_dev_agent.models import save_local_settings
use_ai = sys.argv[1].lower() == "true"
model = sys.argv[2]
saved = save_local_settings({"use_ollama": use_ai, "ollama_model": model})
print(f"[OK] Saved Local AI setting: use_ollama={saved['use_ollama']}, model={saved['ollama_model'] or 'auto'}")
PYEOF

echo ""
echo "Setup complete! Launch anytime via: ./start_linux.sh"
read -r -p "Launch IO Dev Agent Studio now? [Y/n] " run_now
if [[ ! "${run_now:-Y}" =~ ^[Nn]$ ]]; then
  exec ./start_linux.sh
fi
