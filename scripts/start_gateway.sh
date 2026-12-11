#!/usr/bin/env bash
source "$(dirname "$0")/common.sh"
source "$VENV_GATEWAY/bin/activate"
cd "$PROJECT_DIR/gateway"
log "Gateway di http://${GATEWAY_HOST:-0.0.0.0}:${GATEWAY_PORT:-8000}  (docs: /docs)"
exec uvicorn app.main:app --host "${GATEWAY_HOST:-0.0.0.0}" --port "${GATEWAY_PORT:-8000}" \
  --workers 1 --proxy-headers 2>&1 | tee -a "$LOG_DIR/gateway.log"
