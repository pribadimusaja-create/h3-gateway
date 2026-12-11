#!/usr/bin/env bash
# Uji cepat API v2:  H3=http://IP:PORT KEY=rahasia bash examples/client_test.sh foto.jpg
set -euo pipefail
H3="${H3:-http://localhost:8000}"; KEY="${KEY:?set KEY}"; A=(-H "X-API-Key: $KEY")
curl -s "$H3/health" | jq
echo "== video"; J=$(curl -s "${A[@]}" -H 'Content-Type: application/json' "$H3/v1/video" -d '{"prompt":"Perahu kertas hanyut di jalan basah malam hari, suara hujan","seconds":5,"aspect_ratio":"16:9"}')
ID=$(echo "$J" | jq -r .id); echo "$ID"
until [[ "$(curl -s "${A[@]}" "$H3/v1/jobs/$ID" | jq -r .status)" =~ completed|failed|cancelled ]]; do sleep 3; echo -n .; done; echo
curl -s "${A[@]}" "$H3/v1/jobs/$ID" | jq '{status,duration_s,url:.outputs[0].url,error}'
if [[ -n "${1:-}" ]]; then
  echo "== image edit"; curl -s "${A[@]}" "$H3/v1/image/edit?wait=true" -F "prompt=Ubah latar <Picture 1> menjadi pantai senja, pertahankan wajah & pakaian" -F "images=@$1" -F megapixels=4 | jq '{status,duration_s,url:.outputs[0].url,error}'
fi
