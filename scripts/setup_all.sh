#!/usr/bin/env bash
# Setup lengkap jalur ComfyUI (direkomendasikan). Aman diulang.
#   cek GPU → paket sistem → ComfyUI → model H3/FastH3/H3-Image → gateway → resolve workflow
set -euo pipefail
D="$(cd "$(dirname "$0")" && pwd)"
run() { echo; echo "================ $1 ================"; bash "$D/$1" || { echo "[h3:error] Langkah $1 gagal — setup dihentikan."; exit 1; }; }
run 00_check_gpu.sh
run 01_install_system.sh
run comfy/10_install_comfyui.sh
run comfy/11_download_models.sh
run 05_install_gateway.sh
echo; echo "================ resolve workflows ================"
"${WORKSPACE:-/workspace}/venvs/comfyui/bin/python" "$D/comfy/resolve_workflows.py"
echo; echo "Setup selesai. Jalankan: bash scripts/start_all.sh"
