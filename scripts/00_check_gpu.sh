#!/usr/bin/env bash
# Cek GPU, VRAM, disk, dan kecocokan dengan profil.
source "$(dirname "$0")/common.sh"

command -v nvidia-smi >/dev/null || die "nvidia-smi tidak ada — ini bukan instance GPU?"
log "GPU terdeteksi:"
nvidia-smi --query-gpu=index,name,memory.total,compute_cap --format=csv,noheader

CC="$(nvidia-smi --query-gpu=compute_cap --format=csv,noheader | head -1 | tr -d ' ')"
NGPU="$(nvidia-smi -L | wc -l)"
log "Compute capability GPU0: $CC | jumlah GPU: $NGPU"

if [[ "$VIDEO_PROFILE" =~ ^(rtx-pro-6000|rtx-5090|spark)$ ]] && [[ "${CC%%.*}" -lt 10 ]]; then
  warn "Profil $VIDEO_PROFILE memakai NVFP4 → butuh GPU Blackwell (sm_100/sm_120)."
  warn "GPU ini sm_$CC. Gunakan VIDEO_PROFILE=rtx-4090 (FP8) atau sewa GPU Blackwell."
fi

FREE_GB="$(df -BG --output=avail "$WORKSPACE" | tail -1 | tr -dc 0-9)"
NEED=0
has_service video && NEED=$((NEED + 120))
has_service image && NEED=$((NEED + 150))
log "Disk kosong di $WORKSPACE: ${FREE_GB}GB (perkiraan butuh ≥ ${NEED}GB)"
(( FREE_GB >= NEED )) || warn "Disk mungkin tidak cukup! Naikkan disk size saat sewa instance Vast."

RAM_GB="$(free -g | awk '/Mem:/{print $2}')"
log "RAM sistem: ${RAM_GB}GB (offload butuh RAM besar; disarankan ≥ 128GB)"
