#!/usr/bin/env bash
# Worker image edit: MiniMax-H3-Image via SGLang / vLLM-Omni (OpenAI images API).
source "$(dirname "$0")/../common.sh"
source "$VENV_IMAGE/bin/activate"

export CUDA_VISIBLE_DEVICES="${IMAGE_GPUS:-0}"
N="${IMAGE_NUM_GPUS:-1}"
PORT="${IMAGE_WORKER_PORT:-8200}"
MODEL="$MODELS_DIR/MiniMax-H3-Image"
TE="$MODELS_DIR/MiniMax-H3-text-encoder/text_encoder"

case "${IMAGE_BACKEND:-sglang}" in
  sglang)
    ARGS=(--model-path "$MODEL" --text-encoder-path "$TE" --host 127.0.0.1 --port "$PORT" --warmup-mode off)
    (( N > 1 )) && ARGS+=(--num-gpus "$N" --ulysses-degree "$N")
    [[ "${IMAGE_TEXT_ENCODER_CPU_OFFLOAD:-0}" == 1 ]] && ARGS+=(--text-encoder-cpu-offload)
    log "sglang serve ${ARGS[*]}"
    exec sglang serve "${ARGS[@]}" 2>&1 | tee -a "$LOG_DIR/image_worker.log" ;;
  vllm)
    ARGS=("$MODEL" --omni --host 127.0.0.1 --port "$PORT")
    (( N > 1 )) && ARGS+=(--num-gpus "$N" --usp "$N" --text-encoder-tp-size "$N")
    log "vllm serve ${ARGS[*]}"
    exec vllm serve "${ARGS[@]}" 2>&1 | tee -a "$LOG_DIR/image_worker.log" ;;
esac
