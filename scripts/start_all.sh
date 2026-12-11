#!/usr/bin/env bash
# Jalankan worker + gateway di dalam tmux session "h3".
#   lihat:  tmux attach -t h3   (pindah window: Ctrl-b lalu angka)
#   stop:   bash scripts/stop_all.sh
source "$(dirname "$0")/common.sh"
S=h3
tmux has-session -t $S 2>/dev/null && { warn "Session '$S' sudah jalan. Stop dulu: bash scripts/stop_all.sh"; exit 1; }

tmux new-session -d -s $S -n gateway "bash $PROJECT_DIR/scripts/start_gateway.sh; bash"
has_service video && tmux new-window -t $S -n video "bash $PROJECT_DIR/scripts/start_video_worker.sh; bash"
has_service image && tmux new-window -t $S -n image "bash $PROJECT_DIR/scripts/start_image_worker.sh; bash"

log "Berjalan di tmux '$S'. Loading model bisa 5-15 menit."
log "Cek status: curl -s localhost:${GATEWAY_PORT:-8000}/health | jq"
