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

dl() { local repo="$1"; shift
  for i in 1 2 3; do hf download "$repo" "$@" --local-dir "$M" && return 0; warn "ulang ($i)…"; sleep 5; done
  die "Gagal unduh dari $repo"; }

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
log "Model terpasang:"; du -sh "$M"/{diffusion_models,text_encoders,vae,loras} 2>/dev/null
