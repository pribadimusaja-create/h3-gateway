#!/usr/bin/env bash
# Cloudflare Tunnel untuk gateway.
#   CF_TUNNEL_TOKEN diisi → named tunnel (domain tetap, hostname diatur di dashboard Zero Trust)
#   GATEWAY_TUNNEL=1      → quick tunnel *.trycloudflare.com (sementara)
source "$(dirname "$0")/common.sh"
command -v cloudflared >/dev/null || die "cloudflared belum terpasang (jalankan scripts/01_install_system.sh)"
if [[ -n "${CF_TUNNEL_TOKEN:-}" ]]; then
  log "Named tunnel → ${PUBLIC_BASE_URL:-hostname dari dashboard Cloudflare}"
  exec cloudflared tunnel --no-autoupdate run --token "$CF_TUNNEL_TOKEN" 2>&1 | tee "$LOG_DIR/tunnel.log"
else
  log "Quick tunnel (URL sementara)…"
  exec cloudflared tunnel --no-autoupdate --url "http://localhost:${GATEWAY_PORT:-8000}" 2>&1 | tee "$LOG_DIR/tunnel.log"
fi
