#!/usr/bin/env bash
# Paket sistem + uv + huggingface CLI.
source "$(dirname "$0")/common.sh"

SUDO=""; [[ $EUID -ne 0 ]] && SUDO="sudo"
log "Install paket sistem (ffmpeg, git, tmux, build tools)…"
$SUDO apt-get update -y
DEBIAN_FRONTEND=noninteractive $SUDO apt-get install -y --no-install-recommends \
  git git-lfs ffmpeg tmux curl wget ca-certificates build-essential ninja-build \
  python3-dev python3-venv libgl1 libglib2.0-0 jq htop nvtop
git lfs install || true

if ! command -v uv >/dev/null; then
  log "Install uv…"
  curl -LsSf https://astral.sh/uv/install.sh | sh
fi
export PATH="$HOME/.local/bin:$PATH"
grep -q '.local/bin' ~/.bashrc 2>/dev/null || echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/.bashrc

log "Install huggingface CLI (hf) + hf_transfer…"
uv tool install --force "huggingface_hub[cli,hf_transfer]"
hf version 2>/dev/null || hf --help >/dev/null
if ! command -v cloudflared >/dev/null; then
  log "Install cloudflared…"
  ARCH="$(dpkg --print-architecture)"
  curl -fsSL -o /usr/local/bin/cloudflared "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-${ARCH}" \
    && chmod +x /usr/local/bin/cloudflared || warn "Gagal install cloudflared (tunnel tidak tersedia)"
fi
log "Selesai."
