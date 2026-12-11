#!/usr/bin/env bash
source "$(dirname "$0")/common.sh"
export PATH="$HOME/.local/bin:$PATH"
[[ -d "$VENV_GATEWAY" ]] || uv venv --python 3.12 --seed "$VENV_GATEWAY"
source "$VENV_GATEWAY/bin/activate"
uv pip install -r "$PROJECT_DIR/gateway/requirements.txt"
log "Gateway deps OK."

# Secret tetap untuk URL file & tanda tangan webhook (kosong = berganti tiap restart).
ENVF="$PROJECT_DIR/.env"
if [[ -f "$ENVF" ]] && ! grep -qE '^URL_SIGNING_SECRET=.+' "$ENVF"; then
  S="$(openssl rand -hex 32 2>/dev/null || python3 -c 'import secrets;print(secrets.token_hex(32))')"
  if grep -q '^URL_SIGNING_SECRET=' "$ENVF"; then sed -i "s|^URL_SIGNING_SECRET=.*|URL_SIGNING_SECRET=$S|" "$ENVF"
  else echo "URL_SIGNING_SECRET=$S" >> "$ENVF"; fi
  log "URL_SIGNING_SECRET dibuat di .env (salin ke backend web sebagai H3_SIGNING_SECRET)."
fi
