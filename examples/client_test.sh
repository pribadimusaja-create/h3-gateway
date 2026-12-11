#!/usr/bin/env bash
# Contoh pemakaian API. Jalankan dari laptop Anda:
#   GW=http://IP_VAST:PORT_PUBLIK KEY=rahasia bash examples/client_test.sh foto.jpg
set -euo pipefail
GW="${GW:-http://localhost:8000}"; KEY="${KEY:?set KEY=api-key}"
AUTH=(-H "Authorization: Bearer $KEY")

echo "== health";  curl -s "$GW/health"; echo

echo "== text → video (5 detik, 480p)"
JOB=$(curl -s "${AUTH[@]}" -H 'Content-Type: application/json' "$GW/v1/video/generations" -d '{
  "prompt": "Perahu kertas hanyut di jalan kota yang basah hujan pada malam hari, suara hujan dan lalu lintas pelan",
  "seconds": 5, "resolution": "480p", "aspect_ratio": "16:9", "seed": 42 }')
echo "$JOB"; ID=$(echo "$JOB" | jq -r .id)

until [[ "$(curl -s "${AUTH[@]}" "$GW/v1/video/generations/$ID" | jq -r .status)" =~ completed|failed ]]; do
  sleep 5; echo -n "."; done; echo
curl -s "${AUTH[@]}" "$GW/v1/video/generations/$ID" | jq
curl -s "${AUTH[@]}" -o "$ID.mp4" "$GW/v1/video/generations/$ID/content" && echo "tersimpan: $ID.mp4"

if [[ -n "${1:-}" ]]; then
  echo "== image edit dengan $1"
  curl -s "${AUTH[@]}" "$GW/v1/images/edits" \
    -F "prompt=Ubah latar <Picture 1> menjadi pantai saat matahari terbenam, pertahankan wajah dan pakaian" \
    -F "image=@$1" -F "size=1024x1024" -F "seed=7" -F "response_format=b64_json" \
    | jq -r '.data[0].b64_json' | base64 -d > edited.png && echo "tersimpan: edited.png"

  echo "== video dari foto referensi (multipart)"
  curl -s "${AUTH[@]}" "$GW/v1/video/generations/upload" \
    -F "prompt=<Picture 1> berjalan pelan di taman sambil tersenyum ke kamera" \
    -F "seconds=5" -F "images=@$1" | jq
fi
