#!/usr/bin/env bash
# Jalankan semua langkah setup berurutan. Aman diulang.
set -euo pipefail
D="$(cd "$(dirname "$0")" && pwd)"
for s in ../00_check_gpu ../01_install_system 02_install_fastvideo 03_install_image_server ../05_install_gateway 04_download_models; do
  echo; echo "================ $s ================"
  bash "$D/$s.sh" || { echo "[h3:error] Langkah $s gagal — setup dihentikan."; exit 1; }
done
echo; echo "Setup selesai. Jalankan: bash scripts/start_all.sh"
