#!/usr/bin/env bash
source "$(dirname "$0")/common.sh"
export PATH="$HOME/.local/bin:$PATH"
[[ -d "$VENV_GATEWAY" ]] || uv venv --python 3.12 --seed "$VENV_GATEWAY"
source "$VENV_GATEWAY/bin/activate"
uv pip install -r "$PROJECT_DIR/gateway/requirements.txt"
log "Gateway deps OK."
