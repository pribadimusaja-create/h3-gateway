# h3-gateway — Platform & API MiniMax H3 (video + audio) dan H3-Image Edit

Satu server GPU (Vast.ai) yang menyediakan **API publik + platform web** untuk:

| Fitur | Model (open weights) | Kecepatan di 1× RTX PRO 6000* |
|---|---|---|
| 🎬 Teks → video + audio stereo (2–15 dtk) | **FastH3 8-step** (FastVideo, turunan MiniMax-H3) | ±28 dtk / video 5 dtk |
| 🖌 Edit gambar (1–9 referensi + instruksi) | **MiniMax H3-Image** (INT8) | ±21–35 dtk (16 MP) |
| 🖼 Teks → gambar | **MiniMax H3-Image** | ±20–60 dtk |

\* termasuk prompt expander; lebih cepat dengan `megapixels` kecil / `prompt_expansion:false`.

```
 Web Anda (HTTPS)                       Vast.ai GPU
 ┌───────────────────┐   server-to-   ┌──────────────────────────────────────┐
 │ platform/ (statis) │──► proxy PHP ──►│ gateway :8000  (FastAPI, API key,    │
 │ atau app Anda      │   / Node       │   job async, webhook, URL bertanda   │
 └───────────────────┘   (simpan key)  │   tangan, platform bawaan di /app)   │
                                        │        │                             │
                                        │        ▼ localhost                   │
                                        │ ComfyUI :8188 (workflow resmi        │
                                        │   Comfy-Org / FastVideo)             │
                                        └──────────────────────────────────────┘
```

## Isi repo
| Path | Isi |
|---|---|
| `gateway/` | API FastAPI (`app/`), workflow ComfyUI format API + `bindings.json` (`workflows/`) |
| `platform/` | Aplikasi web H3 Studio (Alpine.js 15 KB, tanpa build) — deploy di hosting mana pun, juga tersaji di `/app` gateway |
| `sdk/js/h3-client.js` | SDK JavaScript (browser & Node 18+) |
| `integrations/php/h3-proxy.php` | Proxy untuk hosting PHP (API key aman, tanpa masalah HTTPS) |
| `integrations/node/h3-proxy.mjs` | Proxy Node/Express/Next.js |
| `docs/API.md` | Referensi API + contoh cURL/JS/PHP/Python + webhook |
| `docs/CLOUDFLARE.md` | Domain tetap via Cloudflare Tunnel + penyimpanan hasil di R2 |
| `docs/VAST_ONOFF.md` | Menyalakan/mematikan instance Vast.ai dari backend web (start, stop, idle auto-stop) |
| `docs/GENERATE_FLOW.md` | Alur generate → pantau progres → unduh & simpan hasil (Node/PHP, webhook, tabel DB) |
| `scripts/` | Setup & start di Vast (`setup_all.sh`, `start_all.sh`, `comfy/*`) |
| `scripts/legacy-fastvideo/` | Jalur lama FastVideo/SGLang (tidak direkomendasikan) |

## 1. Deploy server GPU di Vast.ai
**GPU:** Blackwell 96 GB (RTX PRO 6000) direkomendasikan; RTX 5090 bisa dengan resolusi lebih kecil.
**Disk:** ≥ 250 GB. **Lokasi host:** di luar EU, UK, Korea Selatan, AS (lisensi *MiniMax H3 Community License*) dan bukan China (Hugging Face diblokir). **Uji kecepatan internet** dulu — host lambat membuat unduhan ±150 GB sangat lama.

Template: image `vastai/base-image` (CUDA ≥ 12.8), buka port `8000/tcp`, Environment: `HF_TOKEN`, `GATEWAY_API_KEYS`, `URL_SIGNING_SECRET`.
On-start script:
```bash
mkdir -p /workspace && cd /workspace
[ -d h3-gateway/.git ] || git clone https://github.com/pribadimusaja-create/h3-gateway.git /workspace/h3-gateway
git -C /workspace/h3-gateway pull --ff-only || true
nohup bash /workspace/h3-gateway/scripts/vast_onstart.sh >/dev/null 2>&1 &
entrypoint.sh
```
Atau manual di terminal instance:
```bash
cd /workspace && git clone https://github.com/pribadimusaja-create/h3-gateway.git && cd h3-gateway
cp .env.example .env && nano .env          # HF_TOKEN, GATEWAY_API_KEYS, URL_SIGNING_SECRET
bash scripts/setup_all.sh                   # ±15–30 menit (unduh ±150 GB)
bash scripts/start_all.sh                   # tmux "h3": comfyui + gateway (+ tunnel)
curl -s localhost:8000/health | jq
```
Sebelumnya terima lisensi di Hugging Face: `MiniMaxAI/MiniMax-H3`, `Comfy-Org/MiniMax-H3`, `Comfy-Org/MiniMax-H3-Image`, `FastVideo/FastVideo-FastH3-Comfy`, `FastVideo/FastH3-OmniRef-Comfy`.

**Alamat publik & penyimpanan (direkomendasikan):** **Cloudflare Tunnel** memberi domain tetap `https://api.domain-anda.com` tanpa membuka port, dan **Cloudflare R2** menyimpan hasil di `https://cdn.domain-anda.com` — panduan lengkap di [`docs/CLOUDFLARE.md`](docs/CLOUDFLARE.md) (cukup isi `CF_TUNNEL_TOKEN`, `PUBLIC_BASE_URL`, dan variabel `R2_*`).
Alternatif cepat: `GATEWAY_TUNNEL=1` (quick tunnel *.trycloudflare.com, URL berubah tiap restart) atau port Vast `IP:PORT_LUAR`.

## 2. Integrasi ke web Anda
**Direkomendasikan:** proxy server-side, supaya API key tidak terlihat pengunjung dan web HTTPS bisa memanggil gateway HTTP.

- **Hosting PHP:** unggah `integrations/php/h3-proxy.php`, set `H3_GATEWAY_URL` & `H3_GATEWAY_KEY` (env atau edit file). Base URL API = `https://web-anda.com/h3-proxy.php`.
- **Node/Next.js/Express:** `integrations/node/h3-proxy.mjs` (handler siap pakai atau server mandiri). Base URL = `https://web-anda.com/api/h3`.
- Tambahkan login/kuota/billing Anda di fungsi `authorize_user()` / `authorizeUser()`.

**Platform siap pakai:** unggah seluruh folder `platform/` (index.html, app.js, styles.css, h3-client.js, vendor/) ke hosting statis apa pun (cPanel, Netlify, Vercel, S3). Isi `config.js` (`window.H3_API_URL = ".../h3-proxy.php"`) atau atur lewat tombol ⚙ Pengaturan.

**Kode sendiri:** pakai `sdk/js/h3-client.js` atau HTTP biasa — lihat [`docs/API.md`](docs/API.md).

```js
const h3 = new H3Client({ baseUrl: "https://web-anda.com/h3-proxy.php" });
const job = await h3.video({ prompt: "Hujan di Jakarta malam hari, suara klakson jauh", seconds: 5, aspect_ratio: "9:16" });
const done = await h3.wait(job.id);
videoEl.src = done.outputs[0].url;
```

## 3. Operasional
- Log: `/workspace/logs/{comfyui,gateway,tunnel}.log`; hasil: R2 atau `/workspace/outputs/files/`; data job: `/workspace/outputs/jobs/`
- `GET /health` publik hanya berisi status siap & antrean; detail server ada di `GET /v1/status` (butuh API key).
- `tmux attach -t h3` untuk melihat proses; `bash scripts/stop_all.sh` untuk berhenti.
- Hemat biaya: **Stop** instance saat tidak dipakai (model tetap tersimpan, hanya biaya disk); **Destroy** menghapus semua.
- Satu GPU = satu job sekaligus; job lain mengantre otomatis.

## Menambah/ubah workflow
1. Jalankan template resmi di UI ComfyUI sampai sukses (sementara: `COMFY_LISTEN=0.0.0.0 COMFY_TUNNEL=1 bash scripts/comfy/start_comfyui.sh`).
2. `python scripts/comfy/export_history.py` → `gateway/workflows/<nama>.api.json`.
3. Tambah entri di `gateway/workflows/bindings.json` (parameter → `[node_id, input]`). Teks panjang dari template resmi bisa diganti placeholder `@template:<template>#<judul node>` lalu `python scripts/comfy/resolve_workflows.py`.

## Lisensi model
MiniMax H3 / H3-Image: *MiniMax H3 Community License* — wilayah EU, UK, Korea Selatan, AS dikecualikan; pendapatan > US$20 jt/tahun perlu izin tertulis MiniMax; output tidak boleh dipakai melatih model AI lain. Patuhi juga lisensi FastVideo/FastH3 dan ComfyUI.
