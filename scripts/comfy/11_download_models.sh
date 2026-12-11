#!/usr/bin/env bash
# Unduh model MiniMax H3 (video) & H3-Image (edit) versi ComfyUI dari Comfy-Org.
# Varian dipilih untuk 1 GPU 96GB: diffusion INT8 (pruned) + text encoder NVFP4 (Blackwell).
source "$(dirname "$0")/../common.sh"
export PATH="$HOME/.local/bin:$PATH"
source "$WORKSPACE/venvs/comfyui/bin/activate"
M="$WORKSPACE/ComfyUI/models"
export HF_HUB_ENABLE_HF_TRANSFER=0 HF_XET_HIGH_PERFORMANCE=1
[[ -n "${HF_TOKEN:-}" ]] && hf auth login --token "$HF_TOKEN" >/dev/null 2>&1 || true

: "${H3_TE:=qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors}"   # int8_convrot untuk GPU non-Blackwell

# Progres per file (persen, GB, kecepatan) dicetak tiap 5 dtk — tetap terlihat walau output ke log.
# Bila ukuran tidak bertambah 90 dtk, proses hf dihentikan supaya dl() mengulang (lanjut dari .incomplete).
watch_dl() { local f="$1" total="$2" prev=0 still=0
  while sleep 5; do
    # ukur file .incomplete yang sedang ditulis (terbaru), bukan seluruh folder cache:
    # sisa .incomplete dari percobaan yang diulang tidak ikut terhitung (persen tidak lewat 100%).
    local cur; cur=$(find "$M/.cache/huggingface/download" -name '*.incomplete' -printf '%T@ %s\n' 2>/dev/null | sort -n | tail -1 | cut -d' ' -f2); cur=${cur:-0}
    if [[ "$cur" == "$prev" ]]; then still=$((still+1)); else still=0; fi
    if (( still >= 18 )); then warn "unduhan $f diam 90 dtk — diulang"; pkill -f "bin/hf download" || true; still=0; fi
    [[ "$cur" -gt 0 && "$total" -gt 0 ]] || { prev=$cur; continue; }
    awk -v f="$f" -v c="$cur" -v t="$total" -v p="$prev" 'BEGIN{printf "[h3]   %-58s %3d%%  %6.1f/%.1f GB  %5.0f MB/s\n", f, c*100/t, c/2^30, t/2^30, (c-p)/5/2^20}'
    prev=$cur
  done; }
remote_size() { python3 - "$@" <<'PY' 2>/dev/null || echo 0
import sys
from huggingface_hub import HfApi
info = HfApi().get_paths_info(sys.argv[1], [sys.argv[2]])
print(info[0].size if info and getattr(info[0], "size", None) else 0)
PY
}
dl() { local repo="$1"; shift
  for f in "$@"; do
    if [[ -s "$M/$f" ]]; then log "✓ sudah ada: $f"; continue; fi
    local total; total=$(remote_size "$repo" "$f")
    log "↓ $f ($(awk -v t="${total:-0}" 'BEGIN{printf "%.1f", t/2^30}') GB)"
    watch_dl "$(basename "$f")" "${total:-0}" & local W=$!
    local ok=0
    for i in 1 2 3; do hf download "$repo" "$f" --local-dir "$M" >/dev/null 2>&1 && { ok=1; break; }; warn "ulang ($i)…"; sleep 5; done
    kill $W 2>/dev/null || true; wait $W 2>/dev/null || true
    [[ $ok == 1 ]] || die "Gagal unduh $f dari $repo"
    find "$M/.cache/huggingface/download" -name '*.incomplete' -delete 2>/dev/null || true   # buang sisa percobaan gagal
    log "✓ selesai: $f"
  done; }

if has_service video; then
  log "↓ MiniMax H3 video (FL2VA + Ref2VA INT8, TE, VAE, Turbo LoRA)"
  dl Comfy-Org/MiniMax-H3 \
    diffusion_models/minimax_h3_fl2va_pruned_int8_convrot.safetensors \
    diffusion_models/minimax_h3_ref2va_pruned_int8_convrot.safetensors \
    "text_encoders/$H3_TE" \
    vae/minimax_h3_video_vae_fp16.safetensors \
    vae/minimax_h3_audio_vae_fp32.safetensors \
    loras/minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors \
    loras/minimax_h3_fl2v_turbo_4step_v1.0_768p_comfyui_bf16.safetensors \
    loras/minimax_h3_ref2v_turbo_4step_v0.1_comfyui_bf16.safetensors
fi
if has_service video && [[ "${FASTH3:-1}" == 1 ]]; then
  log "↓ FastH3 8-step (FastVideo, versi ComfyUI) + VAE INT8 + TE INT8 (template resmi)"
  dl FastVideo/FastVideo-FastH3-Comfy diffusion_models/fastvideo_fasth3_8step_v2_pruned_int8_convrot.safetensors
  dl FastVideo/FastH3-OmniRef-Comfy  diffusion_models/fasth3_omniref_8step_pruned_int8_convrot.safetensors
  dl Comfy-Org/MiniMax-H3 vae/minimax_h3_video_vae_int8_convrot.safetensors \
     text_encoders/qwen3vl_32b_minimax_h3_int8_convrot.safetensors
fi
if has_service image; then
  log "↓ MiniMax H3-Image (INT8, VAE, prompt expander)"
  dl Comfy-Org/MiniMax-H3-Image \
    diffusion_models/minimax_h3_image_pruned_int8_convrot.safetensors \
    vae/minimax_h3_image_vae_fp16.safetensors \
    "text_encoders/$H3_TE" \
    text_encoders/qwen3.5_9b_w4a8_gptq.safetensors
fi
if has_service video && [[ "${SULPHUR3:-1}" == 1 ]]; then
  log "↓ Sulphur-3 (fine-tune H3, ±45 GB) — dipakai oleh model video 'sulphur3' / 'sulphur3_turbo'"
  M_ROOT="$M"
  M="$M_ROOT/diffusion_models/sulphur3"; mkdir -p "$M"; dl SulphurAI/Sulphur-3 s3.safetensors
  M="$M_ROOT/h3_correctors";            mkdir -p "$M"; dl SulphurAI/Sulphur-3 s3_corrector.safetensors
  M="$M_ROOT"
  # Sulphur-3 turbo memakai Lightning LoRA dari blok H3 video di atas
fi
log "Model terpasang:"; du -sh "$M"/{diffusion_models,text_encoders,vae,loras} 2>/dev/null
