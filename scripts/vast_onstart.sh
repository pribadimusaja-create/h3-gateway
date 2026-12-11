#!/usr/bin/env bash
# On-start script untuk Vast.ai (template memanggil file ini setelah clone).
# Environment Variables di template/instance Vast:
#   GH_TOKEN          token GitHub (read-only) — wajib jika repo private
#   HF_TOKEN          token Hugging Face (lisensi MiniMax-H3 sudah di-accept)
#   GATEWAY_API_KEYS  API key gateway (pisahkan dengan koma)
#   Opsional override .env: SERVICES, VIDEO_PROFILE, VIDEO_GPUS, IMAGE_GPUS, IMAGE_NUM_GPUS, IMAGE_BACKEND, GATEWAY_PORT
# Pertama kali: setup penuh (log: /workspace/setup.log). Restart: langsung start.
mkdir -p /workspace
exec >> /workspace/onstart.log 2>&1
echo "=== onstart $(date) ==="
REPO="${REPO:-pribadimusaja-create/h3-gateway}"
cd /workspace
if [[ ! -d h3-gateway/.git ]]; then
  if [[ -n "${GH_TOKEN:-}" ]]; then URL="https://x-access-token:${GH_TOKEN}@github.com/${REPO}.git"
  else URL="https://github.com/${REPO}.git"; fi
  git clone "$URL" h3-gateway || { echo "Clone gagal: cek GH_TOKEN"; exit 1; }
  git -C h3-gateway remote set-url origin "https://github.com/${REPO}.git"   # token tidak disimpan
fi
cd h3-gateway
[[ -f .env ]] || cp .env.example .env
for k in HF_TOKEN GATEWAY_API_KEYS SERVICES VIDEO_PROFILE VIDEO_GPUS IMAGE_GPUS IMAGE_NUM_GPUS IMAGE_BACKEND GATEWAY_PORT IMAGE_TEXT_ENCODER_CPU_OFFLOAD; do
  v="${!k:-}"; [[ -n "$v" ]] && sed -i "s|^$k=.*|$k=$v|" .env
done
chmod 600 .env
if [[ ! -f /workspace/.h3_setup_done ]]; then
  echo "Setup penuh berjalan… pantau: tail -f /workspace/setup.log"
  bash scripts/setup_all.sh > /workspace/setup.log 2>&1 && touch /workspace/.h3_setup_done \
    || { echo "Setup gagal, lihat /workspace/setup.log"; exit 1; }
fi
bash scripts/start_all.sh
