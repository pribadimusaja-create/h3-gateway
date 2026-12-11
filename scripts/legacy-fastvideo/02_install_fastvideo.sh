#!/usr/bin/env bash
# Install FastVideo (extra fasth3) + build fastvideo-kernel untuk GPU ini.
source "$(dirname "$0")/../common.sh"
has_service video || { log "SERVICES tanpa 'video' — lewati."; exit 0; }
export PATH="$HOME/.local/bin:$PATH"

if [[ ! -d "$FASTVIDEO_DIR/.git" ]]; then
  log "Clone FastVideo…"
  git clone --depth 1 --recurse-submodules --shallow-submodules https://github.com/hao-ai-lab/FastVideo.git "$FASTVIDEO_DIR"
else
  log "Update FastVideo…"; git -C "$FASTVIDEO_DIR" pull --ff-only --depth 1 || warn "git pull gagal, pakai versi yang ada."
fi
# Opsional: kunci ke commit tertentu agar reproducible
if [[ -n "${FASTVIDEO_COMMIT:-}" ]]; then git -C "$FASTVIDEO_DIR" checkout "$FASTVIDEO_COMMIT"; fi
# Submodule (cutlass, dll) wajib untuk build fastvideo-kernel
log "Sinkron submodule (cutlass)…"
git -C "$FASTVIDEO_DIR" submodule update --init --recursive --depth 1

[[ -d "$VENV_VIDEO" ]] || uv venv --python 3.12 --seed "$VENV_VIDEO"
source "$VENV_VIDEO/bin/activate"

TB="$(detect_torch_backend)"
log "Install FastVideo[fasth3] dengan torch backend $TB… (bisa 10-30 menit)"
cd "$FASTVIDEO_DIR"
UV_TORCH_BACKEND="$TB" uv pip install -e ".[fasth3]"

# Kernel harus dibuild di mesin target (sm_120 → 12.0a, GB10 → 12.1a)
if [[ -d "$FASTVIDEO_DIR/fastvideo-kernel" ]]; then
  CC="$(nvidia-smi --query-gpu=compute_cap --format=csv,noheader | head -1 | tr -d ' ')"
  case "$CC" in
    12.0) export TORCH_CUDA_ARCH_LIST="12.0a" FLASHINFER_CUDA_ARCH_LIST="12.0a" ;;
    12.1) export TORCH_CUDA_ARCH_LIST="12.1a" FLASHINFER_CUDA_ARCH_LIST="12.1a" ;;
    10.0) export TORCH_CUDA_ARCH_LIST="10.0a" ;;
    *)    export TORCH_CUDA_ARCH_LIST="$CC" ;;
  esac
  log "Build fastvideo-kernel untuk arch $TORCH_CUDA_ARCH_LIST…"
  MAX_JOBS="${MAX_JOBS:-8}" uv pip install --no-build-isolation -e "$FASTVIDEO_DIR/fastvideo-kernel" \
    || warn "Build kernel gagal — cek docs FastVideo (inference/fasth3_omniref)."
fi

python -c "import fastvideo, torch; print('fastvideo OK, torch', torch.__version__, 'cuda', torch.cuda.is_available())"
log "Config serving yang tersedia:"; ls "$FASTVIDEO_DIR/examples/serving/" 2>/dev/null | grep -i h3 || warn "Tidak ada config H3 di examples/serving — cek versi repo."
