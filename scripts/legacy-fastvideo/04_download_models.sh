#!/usr/bin/env bash
# Download semua model yang dibutuhkan sesuai SERVICES dan VIDEO_PROFILE.
# Bisa diulang: hf download melanjutkan file yang belum selesai.
source "$(dirname "$0")/../common.sh"
export PATH="$HOME/.local/bin:$PATH"

[[ -n "${HF_TOKEN:-}" && "$HF_TOKEN" != hf_xxx* ]] || die "Isi HF_TOKEN di .env dulu."
hf auth login --token "$HF_TOKEN" --add-to-git-credential >/dev/null 2>&1 || true

dl() { # dl <repo> <local_dir> [include patterns...]
  local repo="$1" dir="$2"; shift 2
  local inc=(); for p in "$@"; do inc+=(--include "$p"); done
  log "↓ $repo → $dir ${*:+(include: $*)}"
  for i in 1 2 3; do
    if hf download "$repo" "${inc[@]}" --local-dir "$dir"; then return 0; fi
    warn "Percobaan $i gagal, ulang dalam 10 detik…"; sleep 10
  done
  die "Gagal download $repo. Pastikan lisensi sudah di-accept di huggingface.co/$repo dan wilayah Anda diizinkan."
}

# ---------------- VIDEO: FastH3 OmniRef ----------------
if has_service video; then
  case "$VIDEO_PROFILE" in
    rtx-pro-6000|rtx-5090|spark)
      dl FastVideo/FastH3-OmniRef-NVFP4-QAD   "$MODELS_DIR/FastH3-OmniRef-NVFP4-QAD"
      dl FastVideo/FastH3-NVFP4-VAE-Decoder   "$MODELS_DIR/FastH3-NVFP4-VAE-Decoder" ;;
    rtx-4090)
      # 4090 tidak bisa NVFP4 → repo yang sama berisi varian FP8 / atau pakai checkpoint base.
      dl FastVideo/FastH3-OmniRef-NVFP4-QAD   "$MODELS_DIR/FastH3-OmniRef-NVFP4-QAD"
      warn "Profil rtx-4090: cek model card untuk file FP8 yang dipakai profil ini." ;;
    *) die "VIDEO_PROFILE tidak dikenal: $VIDEO_PROFILE" ;;
  esac
  # Tabel AdaLN (wajib untuk kartu 24/32GB) biasanya ikut di repo OmniRef:
  find "$MODELS_DIR/FastH3-OmniRef-NVFP4-QAD" -name '*adaln*' 2>/dev/null | head -3 || true
fi

# ---------------- IMAGE: MiniMax-H3-Image ----------------
if has_service image; then
  dl MiniMaxAI/MiniMax-H3-Image "$MODELS_DIR/MiniMax-H3-Image"                 # ~69 GB
  dl MiniMaxAI/MiniMax-H3       "$MODELS_DIR/MiniMax-H3-text-encoder" "text_encoder/*"   # ~67 GB
fi

log "Ringkasan ukuran:"; du -sh "$MODELS_DIR"/* 2>/dev/null || true
