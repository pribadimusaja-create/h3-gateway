#!/usr/bin/env bash
# Tempel isi file ini ke kolom "On-start Script" di template Vast.ai.
# Ganti REPO_URL dengan repo git Anda yang berisi project ini (privat boleh, pakai token).
# Instance pertama kali: setup penuh. Restart berikutnya: langsung start.
REPO_URL="${REPO_URL:-https://github.com/pribadimusaja-create/h3-gateway.git}"
cd /workspace
[[ -d h3-gateway ]] || git clone "$REPO_URL" h3-gateway
cd h3-gateway
# HF_TOKEN & GATEWAY_API_KEYS sebaiknya diisi via "Environment Variables" di template Vast:
[[ -f .env ]] || { cp .env.example .env
  [[ -n "${HF_TOKEN:-}" ]] && sed -i "s|^HF_TOKEN=.*|HF_TOKEN=$HF_TOKEN|" .env
  [[ -n "${GATEWAY_API_KEYS:-}" ]] && sed -i "s|^GATEWAY_API_KEYS=.*|GATEWAY_API_KEYS=$GATEWAY_API_KEYS|" .env
  [[ -n "${VIDEO_PROFILE:-}" ]] && sed -i "s|^VIDEO_PROFILE=.*|VIDEO_PROFILE=$VIDEO_PROFILE|" .env; }
if [[ ! -f /workspace/.h3_setup_done ]]; then
  bash scripts/setup_all.sh > /workspace/setup.log 2>&1 && touch /workspace/.h3_setup_done
fi
bash scripts/start_all.sh
