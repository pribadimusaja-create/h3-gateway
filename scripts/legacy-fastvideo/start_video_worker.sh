#!/usr/bin/env bash
# Worker video: FastVideo `fastvideo serve` (FastH3 OmniRef) di port VIDEO_WORKER_PORT.
source "$(dirname "$0")/../common.sh"
source "$VENV_VIDEO/bin/activate"
cd "$FASTVIDEO_DIR"

MODEL_DIR="$MODELS_DIR/FastH3-OmniRef-NVFP4-QAD"
DECODER="$(find "$MODELS_DIR/FastH3-NVFP4-VAE-Decoder" -name '*.safetensors' 2>/dev/null | head -1 || true)"
ADALN="$(find "$MODEL_DIR" -name '*adaln*.pt' 2>/dev/null | head -1 || true)"

export CUDA_VISIBLE_DEVICES="${VIDEO_GPUS:-0}"
export FASTVIDEO_ATTENTION_BACKEND=VIDEO_SPARSE_ATTN_H3
export FASTVIDEO_H3_VSA_FP4_PREFIX=fp8
[[ -n "$ADALN" ]] && export FASTVIDEO_H3_ADALN_TABLE="$ADALN"

case "$VIDEO_PROFILE" in
  rtx-pro-6000) CFG=openai_fasth3_omniref_rtx_pro6000.yaml; export FASTVIDEO_H3_VSA_FP4=1 FASTVIDEO_H3_VAE_TILE_BATCH=4 ;;
  rtx-5090)     CFG=openai_fasth3_omniref_rtx5090.yaml;     export FASTVIDEO_H3_VSA_FP4=1 FASTVIDEO_H3_VAE_TILE_BATCH=4 ;;
  spark)        CFG=openai_fasth3_omniref_spark.yaml;       export FASTVIDEO_H3_VSA_FP4=1 FASTVIDEO_H3_VAE_TILE_BATCH=12 ;;
  rtx-4090)     CFG=openai_fasth3_omniref_rtx5090.yaml      # basis, lalu override offload 4090:
                export FASTVIDEO_H3_VSA_FP4=0 FASTVIDEO_LAYERWISE_OFFLOAD_BUFFERS=1 FASTVIDEO_LAYERWISE_RESIDENT_BLOCKS=16 \
                       FASTVIDEO_H3_FFN_CHUNK_TOKENS=16384 FASTVIDEO_H3_PINNED_SWAP=0 FASTVIDEO_H3_VAE_TILE_BATCH=4 \
                       PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True ;;
esac
[[ -n "$DECODER" && "$VIDEO_PROFILE" != rtx-4090 ]] && export FASTVIDEO_H3_VAE_NVFP4_DECODER="$DECODER"

SRC="examples/serving/$CFG"
[[ -f "$SRC" ]] || die "Config $SRC tidak ditemukan. Lihat: ls examples/serving/"
# Salin config & arahkan model_path ke folder lokal + port worker.
GEN_CFG="$WORKSPACE/fastvideo_serve.yaml"
python - "$SRC" "$GEN_CFG" "$MODEL_DIR" "${VIDEO_WORKER_PORT:-8100}" "$OUTPUT_DIR" <<'PY'
import sys, yaml
src, dst, model, port, out = sys.argv[1:]
cfg = yaml.safe_load(open(src))
def patch(d):
    if isinstance(d, dict):
        for k, v in list(d.items()):
            if k == "model_path": d[k] = model
            elif k == "port": d[k] = int(port)
            elif k == "host": d[k] = "127.0.0.1"
            elif k == "media_roots": d[k] = list(set((v or []) + [out]))
            else: patch(v)
    elif isinstance(d, list):
        for x in d: patch(x)
patch(cfg)
yaml.safe_dump(cfg, open(dst, "w"), sort_keys=False)
print("config ->", dst)
PY

log "Start FastVideo serve ($VIDEO_PROFILE) di 127.0.0.1:${VIDEO_WORKER_PORT:-8100} pada GPU $CUDA_VISIBLE_DEVICES"
exec fastvideo serve --config "$GEN_CFG" 2>&1 | tee -a "$LOG_DIR/video_worker.log"
