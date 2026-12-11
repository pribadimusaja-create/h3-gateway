#!/usr/bin/env bash
# Jalankan ComfyUI (localhost) + gateway di tmux session "h3".
#   lihat: tmux attach -t h3   (pindah window: Ctrl-b lalu 0/1/2)   stop: bash scripts/stop_all.sh
source "$(dirname "$0")/common.sh"
S=h3
tmux has-session -t $S 2>/dev/null && { warn "Session '$S' sudah jalan. Stop dulu: bash scripts/stop_all.sh"; exit 1; }

# resolve workflow bila belum
[[ -d "$PROJECT_DIR/gateway/workflows/resolved" ]] || "$WORKSPACE/venvs/comfyui/bin/python" "$PROJECT_DIR/scripts/comfy/resolve_workflows.py"

tmux new-session -d -s $S -n comfyui "bash $PROJECT_DIR/scripts/comfy/start_comfyui.sh; bash"
tmux new-window -t $S -n gateway "bash $PROJECT_DIR/scripts/start_gateway.sh; bash"
if [[ "${GATEWAY_TUNNEL:-0}" == 1 ]] && command -v cloudflared >/dev/null; then
  tmux new-window -t $S -n tunnel "cloudflared tunnel --no-autoupdate --url http://localhost:${GATEWAY_PORT:-8000} 2>&1 | tee $LOG_DIR/tunnel.log; bash"
fi

log "Berjalan di tmux '$S'. ComfyUI butuh ±20 dtk untuk siap."
log "Cek: curl -s localhost:${GATEWAY_PORT:-8000}/health | jq"
if [[ "${GATEWAY_TUNNEL:-0}" == 1 ]]; then
  for i in $(seq 1 20); do
    U="$(grep -o 'https://[a-z0-9-]*\.trycloudflare\.com' "$LOG_DIR/tunnel.log" 2>/dev/null | head -1)"
    [[ -n "$U" ]] && { log "URL HTTPS publik gateway: $U   (platform: $U/app/)"; break; }; sleep 2
  done
fi
