#!/usr/bin/env bash
# Install server untuk MiniMax-H3-Image (image edit). FastVideo belum mendukung H3-Image,
# jadi dipakai SGLang (default) atau vLLM-Omni — keduanya disebut di model card resmi.
source "$(dirname "$0")/../common.sh"
has_service image || { log "SERVICES tanpa 'image' — lewati."; exit 0; }
export PATH="$HOME/.local/bin:$PATH"

[[ -d "$VENV_IMAGE" ]] || uv venv --python 3.12 --seed "$VENV_IMAGE"
source "$VENV_IMAGE/bin/activate"
TB="$(detect_torch_backend)"

case "${IMAGE_BACKEND:-sglang}" in
  sglang)
    log "Install SGLang (diffusion)…"
    UV_TORCH_BACKEND="$TB" uv pip install --prerelease=allow "sglang[diffusion]"
    sglang --help >/dev/null && log "sglang OK" ;;
  vllm)
    log "Install vLLM + vLLM-Omni…"
    UV_TORCH_BACKEND="$TB" uv pip install vllm vllm-omni
    vllm --help >/dev/null && log "vllm OK" ;;
  *) die "IMAGE_BACKEND tidak dikenal: $IMAGE_BACKEND" ;;
esac
