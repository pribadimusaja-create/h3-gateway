#!/usr/bin/env bash
# Dimuat oleh semua script. Membaca .env dan menyiapkan variabel bersama.
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
if [[ -f "$PROJECT_DIR/.env" ]]; then
  set -a; source "$PROJECT_DIR/.env"; set +a
else
  echo "[!] $PROJECT_DIR/.env belum ada. Jalankan: cp .env.example .env lalu isi HF_TOKEN." >&2
  exit 1
fi

: "${WORKSPACE:=/workspace}"
: "${MODELS_DIR:=$WORKSPACE/models}"
: "${OUTPUT_DIR:=$WORKSPACE/outputs}"
: "${HF_HOME:=$WORKSPACE/hf-cache}"
: "${VIDEO_PROFILE:=rtx-pro-6000}"
: "${SERVICES:=video,image}"
export HF_HOME HF_TOKEN
export HF_HUB_ENABLE_HF_TRANSFER=1

FASTVIDEO_DIR="$WORKSPACE/FastVideo"
VENV_VIDEO="$WORKSPACE/venvs/fastvideo"
VENV_IMAGE="$WORKSPACE/venvs/image"
VENV_GATEWAY="$WORKSPACE/venvs/gateway"
LOG_DIR="$WORKSPACE/logs"
mkdir -p "$MODELS_DIR" "$OUTPUT_DIR" "$HF_HOME" "$LOG_DIR" "$WORKSPACE/venvs"

has_service() { [[ ",$SERVICES," == *",$1,"* ]]; }
log()  { echo -e "\033[1;32m[h3]\033[0m $*"; }
warn() { echo -e "\033[1;33m[h3:warn]\033[0m $*" >&2; }
die()  { echo -e "\033[1;31m[h3:error]\033[0m $*" >&2; exit 1; }

# Deteksi versi CUDA driver -> backend torch untuk uv
detect_torch_backend() {
  local cuda
  cuda="$(nvidia-smi 2>/dev/null | grep -oP 'CUDA Version: \K[0-9]+' || echo 12)"
  if (( cuda >= 13 )); then echo cu130; else echo cu126; fi
}
