# Cloudflare Tunnel + R2

Hasil akhir: gateway di `https://api.domain-anda.com` (tanpa buka port, tanpa IP Vast) dan file hasil di
`https://cdn.domain-anda.com/h3/...` (R2, tanpa biaya egress). Server GPU bisa diganti kapan saja tanpa mengubah URL.

Prasyarat: domain Anda sudah memakai DNS Cloudflare.

## 1. Named tunnel untuk gateway
1. Cloudflare dashboard → **Zero Trust** → **Networks → Tunnels** → **Create a tunnel** → tipe **Cloudflared**, beri nama `h3-gateway`.
2. Pada langkah instalasi, salin **token** (string panjang setelah `--token`). Jangan jalankan perintah instalasinya; server kita menjalankannya sendiri.
3. Tab **Public Hostname** → Add: subdomain `api`, domain `domain-anda.com`, Service **HTTP** `localhost:8000`.
4. Di server (`.env` atau Environment template Vast):
   ```
   CF_TUNNEL_TOKEN=<token>
   PUBLIC_BASE_URL=https://api.domain-anda.com
   ```
5. `bash scripts/stop_all.sh && bash scripts/start_all.sh` → cek `https://api.domain-anda.com/health`.

Opsional: lindungi `/docs` atau seluruh API dengan **Cloudflare Access** / WAF rate limiting (Security → WAF → Rate limiting rules) supaya tidak bisa di-spam.

## 2. R2 untuk file hasil
1. Dashboard → **R2 Object Storage** → **Create bucket** `h3-media` (lokasi: Asia-Pacific bila pengguna di Indonesia).
2. Bucket → **Settings → Custom Domains** → **Connect domain** `cdn.domain-anda.com` (atau aktifkan *r2.dev* untuk uji coba).
3. Bucket → **Settings → CORS policy** (diperlukan untuk tombol "Edit gambar ini" di platform yang mengambil file via `fetch`):
   ```json
   [{ "AllowedOrigins": ["https://web-anda.com", "https://api.domain-anda.com"],
      "AllowedMethods": ["GET", "HEAD"], "AllowedHeaders": ["*"], "MaxAgeSeconds": 86400 }]
   ```
4. R2 → **Manage R2 API Tokens** → **Create API token** → izin **Object Read & Write**, batasi ke bucket `h3-media`. Simpan **Access Key ID** & **Secret Access Key**; Account ID ada di halaman R2.
5. Di server:
   ```
   R2_ACCOUNT_ID=<account id>
   R2_ACCESS_KEY_ID=<access key id>
   R2_SECRET_ACCESS_KEY=<secret>
   R2_BUCKET=h3-media
   R2_PUBLIC_BASE_URL=https://cdn.domain-anda.com     # kosongkan untuk URL presigned (bucket privat)
   ```
6. Restart gateway, cek `GET /v1/status` (butuh API key) → `"storage": "r2"`.

Perilaku:
- `R2_PUBLIC_BASE_URL` diisi → `outputs[].url` permanen di domain CDN Anda (siapa pun yang tahu URL bisa membuka; nama file acak).
- kosong → URL presigned berlaku `R2_PRESIGN_TTL_S` (default 7 hari), dibuat ulang setiap kali job dibaca.
- File tidak lagi disimpan di disk server kecuali `KEEP_LOCAL_COPY=true`.
- Atur masa simpan otomatis di bucket → **Settings → Object lifecycle rules** (mis. hapus prefix `h3/` setelah 30 hari).

## Arsitektur
```
Pengunjung ─► web-anda.com (platform + proxy PHP/Node)
                    │  server-to-server, X-API-Key
                    ▼
            api.domain-anda.com ── Cloudflare Tunnel ──► Vast GPU: gateway :8000 ─► ComfyUI :8188
                                                                   │ unggah hasil
                                                                   ▼
Pengunjung ◄── cdn.domain-anda.com ◄────────────────────── R2 bucket h3-media
```
