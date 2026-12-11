#!/usr/bin/env bash
# Install ComfyUI terbaru (mendukung node MiniMax H3 & H3-Image secara native).
source "$(dirname "$0")/../common.sh"
export PATH="$HOME/.local/bin:$PATH"
COMFY_DIR="$WORKSPACE/ComfyUI"
VENV_COMFY="$WORKSPACE/venvs/comfyui"

command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh
if [[ ! -d "$COMFY_DIR/.git" ]]; then
  log "Clone ComfyUI…"
  git clone --depth 1 https://github.com/comfyanonymous/ComfyUI.git "$COMFY_DIR"
else
  log "Update ComfyUI…"; git -C "$COMFY_DIR" pull --ff-only || warn "git pull gagal"
fi

[[ -d "$VENV_COMFY" ]] || uv venv --python 3.12 --seed "$VENV_COMFY"
source "$VENV_COMFY/bin/activate"
TB="$(detect_torch_backend)"
log "Install PyTorch ($TB)…"
uv pip install torch torchvision torchaudio --index-url "https://download.pytorch.org/whl/$TB"
log "Install requirements ComfyUI…"
uv pip install -r "$COMFY_DIR/requirements.txt"
uv pip install -U "huggingface_hub[hf_xet]" websocket-client

python - <<'PY'
import torch
print("torch", torch.__version__, "cuda", torch.version.cuda, "gpu", torch.cuda.get_device_name(0), "cap", torch.cuda.get_device_capability(0))
PY
log "ComfyUI terpasang di $COMFY_DIR"
