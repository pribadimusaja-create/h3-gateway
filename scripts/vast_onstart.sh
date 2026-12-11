#!/usr/bin/env bash
# On-start Vast.ai: template meng-clone repo lalu memanggil script ini.
# Env di template: HF_TOKEN, GATEWAY_API_KEYS (wajib); opsional URL_SIGNING_SECRET, CORS_ORIGINS,
# PUBLIC_BASE_URL, GATEWAY_TUNNEL, SERVICES, H3_TE, DEFAULT_PROMPT_EXPANSION.
# Pertama kali: setup penuh (log /workspace/setup.log). Restart: langsung start.
mkdir -p /workspace
exec >> /workspace/onstart.log 2>&1
echo "=== onstart $(date) ==="
cd /workspace/h3-gateway || exit 1
[[ -f .env ]] || cp .env.example .env
for k in HF_TOKEN GATEWAY_API_KEYS URL_SIGNING_SECRET CF_TUNNEL_TOKEN R2_ACCOUNT_ID R2_ACCESS_KEY_ID R2_SECRET_ACCESS_KEY R2_BUCKET R2_PUBLIC_BASE_URL CORS_ORIGINS PUBLIC_BASE_URL GATEWAY_TUNNEL SERVICES H3_TE DEFAULT_PROMPT_EXPANSION GATEWAY_PORT SULPHUR3 DEFAULT_VIDEO_MODEL; do
  v="${!k:-}"; [[ -n "$v" ]] && sed -i "s|^$k=.*|$k=$v|" .env
done
# CF_TUNNEL_TOKEN: bila yang ditempel perintah lengkap (cloudflared … <token>), ambil kata terakhir saja.
if [[ -n "${CF_TUNNEL_TOKEN:-}" ]]; then
  T="${CF_TUNNEL_TOKEN##* }"; T="${T//\"/}"
  if grep -q '^CF_TUNNEL_TOKEN=' .env; then sed -i "s|^CF_TUNNEL_TOKEN=.*|CF_TUNNEL_TOKEN=$T|" .env; else echo "CF_TUNNEL_TOKEN=$T" >> .env; fi
fi
chmod 600 .env
if [[ ! -f /workspace/.h3_setup_done ]]; then
  echo "Setup penuh berjalan… pantau: tail -f /workspace/setup.log"
  bash scripts/setup_all.sh > /workspace/setup.log 2>&1 && touch /workspace/.h3_setup_done \
    || { echo "Setup gagal, lihat /workspace/setup.log"; exit 1; }
fi
bash scripts/start_all.sh
