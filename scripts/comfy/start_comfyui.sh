#!/usr/bin/env bash
# Jalankan ComfyUI (backend untuk gateway). Default hanya localhost.
# COMFY_LISTEN=0.0.0.0 untuk membuka UI; COMFY_TUNNEL=1 untuk link Cloudflare sementara.
source "$(dirname "$0")/../common.sh"
source "$WORKSPACE/venvs/comfyui/bin/activate"
cd "$WORKSPACE/ComfyUI"
PORT="${COMFY_PORT:-8188}"
if [[ "${COMFY_TUNNEL:-0}" == 1 ]] && command -v cloudflared >/dev/null; then
  (sleep 5; cloudflared tunnel --url "http://localhost:$PORT" 2>&1 | grep --line-buffered -o 'https://[a-z0-9-]*\.trycloudflare\.com' | head -1 | sed 's/^/[h3] UI ComfyUI: /') &
fi
exec python main.py --listen "${COMFY_LISTEN:-127.0.0.1}" --port "$PORT" \
  --output-directory "$OUTPUT_DIR/comfy" ${COMFY_ARGS:-} 2>&1 | tee -a "$LOG_DIR/comfyui.log"
