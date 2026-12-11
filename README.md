# h3-gateway — API Gateway FastVideo + MiniMax H3 di Vast.ai

Satu API publik untuk:

| Fitur | Model | Engine (worker) |
|---|---|---|
| **Video H3** (teks / foto / audio referensi → video + audio stereo, 5/10/15 dtk) | `FastVideo/FastH3-OmniRef-NVFP4-QAD` (versi cepat 8-step dari MiniMax-H3) | FastVideo `fastvideo serve` |
| **H3 Image Edit** (1–16 gambar referensi + instruksi) & text-to-image | `MiniMaxAI/MiniMax-H3-Image` + text encoder dari `MiniMaxAI/MiniMax-H3` | SGLang (default) atau vLLM-Omni |

> FastVideo saat ini **tidak** punya pipeline image edit H3, jadi image edit dijalankan di SGLang/vLLM-Omni — gateway menyatukan keduanya.

```
klien ──HTTPS──► gateway :8000 (FastAPI, API key, antrean job, simpan file)
                    ├──► video worker :8100  FastVideo serve  (GPU 0)
                    └──► image worker :8200  SGLang serve     (GPU 1-2)
```

## ⚠️ Sebelum mulai
1. **Lisensi & wilayah** — bobot H3 memakai *MiniMax H3 Community License*: wilayah EU, UK, Korea Selatan, dan AS **dikecualikan**; pendapatan > US$20 jt/tahun perlu izin tertulis. Login ke huggingface.co, buka `MiniMaxAI/MiniMax-H3`, `MiniMaxAI/MiniMax-H3-Image`, dan repo FastVideo/FastH3-*, lalu klik *accept*. **Pilih host Vast yang lokasinya di luar wilayah terkecuali** (mis. Asia selain Korea).
2. Buat token HF (Read) di huggingface.co/settings/tokens.

## Rekomendasi instance Vast.ai
Model NVFP4 butuh GPU **Blackwell** (RTX PRO 6000 / RTX 5090 / B200).

| Skenario | GPU | Disk | `.env` |
|---|---|---|---|
| Uji coba video saja | 1× RTX PRO 6000 96GB | 200 GB | `SERVICES=video` `VIDEO_PROFILE=rtx-pro-6000` |
| Uji coba murah video 480p | 1× RTX 5090 32GB, RAM ≥128GB | 200 GB | `SERVICES=video` `VIDEO_PROFILE=rtx-5090` |
| Image edit saja | 2× RTX PRO 6000 | 250 GB | `SERVICES=image` `IMAGE_GPUS=0,1` `IMAGE_NUM_GPUS=2` |
| **Produksi (video + image)** | **3× RTX PRO 6000** | **400 GB** | default `.env.example` |

Ukuran unduhan: video ±70 GB, image ±135 GB (DiT 66 GB + text encoder 67 GB).
Template image: **`vastai/pytorch` (CUDA 12.8+/13)** atau `nvidia/cuda:13.0.1-devel-ubuntu24.04`. Buka port **8000/tcp**.

## Langkah cepat (di terminal instance Vast)
```bash
cd /workspace
# salin project: scp -P <PORT_SSH> -r h3-gateway root@<IP>:/workspace/   atau git clone repo Anda
cd h3-gateway
cp .env.example .env && nano .env        # isi HF_TOKEN, GATEWAY_API_KEYS, profil, GPU
bash scripts/setup_all.sh                 # install semua + download model (lama: 30-90 menit)
bash scripts/start_all.sh                 # jalankan di tmux "h3"
curl -s localhost:8000/health
```
Alamat publik: di Vast → *Instances* → klik IP:port → cari mapping `8000/tcp`.

### Otomatis via template Vast
Isi **On-start Script** dengan `bash /workspace/h3-gateway/scripts/vast_onstart.sh` setelah clone (lihat template), dan Environment Variables `GH_TOKEN`, `HF_TOKEN`, `GATEWAY_API_KEYS`, `SERVICES`, `VIDEO_PROFILE`, plus `-p 8000:8000`.

## Script
| Script | Fungsi |
|---|---|
| `00_check_gpu.sh` | cek GPU, arsitektur (Blackwell?), disk, RAM |
| `01_install_system.sh` | ffmpeg, tmux, build tools, `uv`, `hf` CLI |
| `02_install_fastvideo.sh` | clone FastVideo, `uv pip install -e ".[fasth3]"`, build `fastvideo-kernel` |
| `03_install_image_server.sh` | SGLang diffusion / vLLM-Omni |
| `04_download_models.sh` | download semua model (auto retry, bisa dilanjutkan) |
| `05_install_gateway.sh` | dependensi gateway |
| `start_all.sh` / `stop_all.sh` | jalankan / hentikan semua (tmux) |

Log: `/workspace/logs/*.log` · Hasil: `/workspace/outputs/files/`

## API
Header semua request: `Authorization: Bearer <GATEWAY_API_KEY>`. Dokumentasi interaktif: `http://IP:PORT/docs`.

**Video (async)**
```bash
curl -X POST $GW/v1/video/generations -H "Authorization: Bearer $KEY" -H 'Content-Type: application/json' \
  -d '{"prompt":"kucing oranye melompat ke sofa, suara dengkuran","seconds":5,"resolution":"480p","aspect_ratio":"9:16"}'
# → {"id":"video_xxx","status":"queued"}
curl $GW/v1/video/generations/video_xxx -H "Authorization: Bearer $KEY"          # status
curl -o out.mp4 $GW/v1/video/generations/video_xxx/content -H "Authorization: Bearer $KEY"
```
Referensi: `image_refs` / `audio_refs` / `video_refs` (URL atau data URL base64), atau upload file langsung ke `POST /v1/video/generations/upload` (multipart `images`, `audios`). Di prompt, rujuk gambar dengan `<Picture 1>`, `<Picture 2>`…

**Image edit**
```bash
curl $GW/v1/images/edits -H "Authorization: Bearer $KEY" \
  -F "prompt=Pakaikan jaket dari <Picture 2> ke orang di <Picture 1>" \
  -F image=@orang.jpg -F image=@jaket.jpg -F size=1024x1024 -F seed=7
```
Respons default berisi `data[0].url` (unduh dengan header Authorization yang sama); pakai `response_format=b64_json` untuk base64.

**Text-to-image:** `POST /v1/images/generations` `{"prompt": "...", "size": "1024x1024"}`

Uji semuanya: `GW=http://IP:PORT KEY=... bash examples/client_test.sh foto.jpg`

## Catatan teknis / penyesuaian
- **Format request worker video**: gateway mengirim body OpenAI-style (`prompt`, `size`, `seconds`, `num_frames`, `references`) ke `VIDEO_UPSTREAM_PATH` (`/v1/videos`). Jika FastVideo versi Anda memakai nama field lain, ubah **hanya** fungsi `build_video_payload()` di `gateway/app/main.py`. Cek config di `/workspace/FastVideo/examples/serving/openai_fasth3_omniref_*.yaml`.
- H3-Image hanya menerima `num_inference_steps=6` dan `guidance_scale=1` (gateway sudah mengunci), dan tidak mendukung `negative_prompt`.
- RTX 4090/5090: satu klip per proses dianjurkan; biarkan `MAX_CONCURRENT_VIDEO=1`.
- Keamanan: ganti `GATEWAY_API_KEYS`; worker hanya listen di 127.0.0.1, yang terbuka hanya gateway. Untuk HTTPS taruh Cloudflare Tunnel / Caddy di depan port 8000.
- Hemat biaya: **Stop** instance saat tidak dipakai (disk tetap ditagih kecil, model tidak perlu diunduh ulang); **Destroy** menghapus semuanya.
