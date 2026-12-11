# H3 Gateway API v2

Base URL: alamat gateway Anda (mis. `http://IP_VAST:PORT` atau tunnel `https://xxx.trycloudflare.com`),
atau **URL proxy di web Anda** (`https://web-anda.com/api/h3`) — direkomendasikan untuk web publik.

Autentikasi: header `X-API-Key: <key>` **atau** `Authorization: Bearer <key>` (tidak perlu bila lewat proxy).
Dokumentasi interaktif (Swagger): `GET /docs` di gateway.

## Alur
1. `POST` pekerjaan → respons `202` berisi `id` dan `status: "pending"`.
2. Poll `GET /v1/jobs/{id}` tiap 2 detik **atau** pasang `webhook_url` **atau** tambah `?wait=true` (sinkron, maks ±5 menit).
3. Saat `status: "completed"`, `outputs[].url` bisa langsung dipakai di `<img>`/`<video>` tanpa API key:
   URL CDN R2 permanen (bila `R2_PUBLIC_BASE_URL` diisi), URL presigned R2 (7 hari), atau URL gateway bertanda tangan (24 jam) bila R2 tidak dipakai. `outputs[].storage` = `r2` | `local`.

Status: `pending` → `queued` (`queue_position`) → `running` → `completed` | `failed` (`error`) | `cancelled`.

Selama berjalan, job juga berisi:
| field | contoh | keterangan |
|---|---|---|
| `progress` | `58` | persen 0–100 (berbobot per tahap, selalu naik; 100 saat selesai) |
| `stage` | `"Sampling 3/8"` | tahap saat ini: Menunggu antrean, Memuat model, Prompt expander 62%, Encode prompt, Sampling n/N, Decode, Menyimpan |
| `eta_s` | `12` | perkiraan sisa detik (mulai muncul setelah ±5%) |

Cukup poll `GET /v1/jobs/{id}` tiap 1–2 detik untuk menampilkan progress bar.

## Endpoint

### `POST /v1/video` — teks → video + audio stereo (FastH3 8-step)
JSON:
| field | tipe | default | keterangan |
|---|---|---|---|
| `prompt` | string | wajib | adegan, gerakan kamera, suara, dialog |
| `seconds` | number 2–15 | 5 | durasi |
| `aspect_ratio` | string | `16:9` | lihat `GET /v1/models` |
| `resolution` | `480p`\|`720p`\|`768p` | `480p` | 768p = kualitas maks H3 open weights |
| `model` | `sulphur3_turbo`\|`sulphur3`\|`fasth3` | `DEFAULT_VIDEO_MODEL` (sulphur3_turbo) | opsional, boleh dikosongkan. `fasth3` tercepat (8 langkah); `sulphur3_turbo` = Sulphur-3 + Lightning LoRA (6 langkah); `sulphur3` = Sulphur-3 penuh (20 langkah, paling lama). Sulphur-3 butuh `SULPHUR3=1` saat setup; bila belum diunduh → 503 |
| `seed` | int | acak | untuk hasil yang bisa diulang |
| `webhook_url` | URL | – | dipanggil saat selesai/gagal |

### `POST /v1/image/edit` — 1–9 gambar + instruksi → gambar (H3-Image)
`multipart/form-data`:
| field | keterangan |
|---|---|
| `prompt` | instruksi; rujuk gambar dengan `<Picture 1>`, `<Picture 2>`, … |
| `images` | file (boleh diulang, urutan = nomor Picture) |
| `image_urls` | alternatif: JSON array / satu per baris, URL `http(s)` atau `data:image/...;base64,` |
| `megapixels` | 0.25–16 (default 4) |
| `seed`, `prompt_expansion` (true/false), `webhook_url` | opsional |

### `POST /v1/image/generate` — teks → gambar (H3-Image)
JSON: `prompt`, `aspect_ratio` (default `1:1`), `megapixels` (0.25–16, default 4), `seed`, `prompt_expansion`, `webhook_url`.

### Lainnya
- `GET /v1/jobs/{id}` · `GET /v1/jobs?limit=50` · `DELETE /v1/jobs/{id}` (batalkan)
- `GET /v1/models` — workflow terpasang, daftar aspect ratio, batas parameter
- `GET /health` — publik: `{"status":"ok","ready":true,"queue":0}` (503 saat server belum siap)
- `GET /v1/status` — detail server, workflow, penyimpanan (butuh API key)

## Contoh

**cURL**
```bash
curl -X POST "$H3/v1/video" -H "X-API-Key: $KEY" -H 'Content-Type: application/json' \
  -d '{"prompt":"Kucing oranye melompat ke sofa, dengkuran lembut","seconds":5,"aspect_ratio":"9:16","resolution":"768p"}'
curl "$H3/v1/jobs/video_xxx" -H "X-API-Key: $KEY"

curl -X POST "$H3/v1/image/edit?wait=true" -H "X-API-Key: $KEY" \
  -F "prompt=Pakaikan jaket dari <Picture 2> ke orang di <Picture 1>" -F images=@orang.jpg -F images=@jaket.jpg
```

**JavaScript (SDK `sdk/js/h3-client.js`)**
```js
import { H3Client } from "./h3-client.js";
const h3 = new H3Client({ baseUrl: "https://web-anda.com/api/h3" });     // via proxy, tanpa apiKey
const job = await h3.imageEdit({ prompt: "Ubah latar <Picture 1> jadi pantai", images: [input.files[0]] });
const done = await h3.wait(job.id, { onUpdate: j => console.log(j.progress + "%", j.stage) });
img.src = done.outputs[0].url;
```

**PHP (server-side, langsung ke gateway)**
```php
$ch = curl_init("$H3/v1/video");
curl_setopt_array($ch, [CURLOPT_POST => true, CURLOPT_RETURNTRANSFER => true,
  CURLOPT_HTTPHEADER => ["X-API-Key: $KEY", "Content-Type: application/json"],
  CURLOPT_POSTFIELDS => json_encode(["prompt" => "Hujan di Jakarta malam hari", "seconds" => 5,
                                     "webhook_url" => "https://web-anda.com/h3-webhook.php"])]);
$job = json_decode(curl_exec($ch), true);   // simpan $job['id'] di database Anda
```

**Python**
```python
import requests, time
H = {"X-API-Key": KEY}
job = requests.post(f"{H3}/v1/image/generate", json={"prompt": "logo kopi minimalis", "megapixels": 1}, headers=H).json()
while job["status"] not in ("completed", "failed", "cancelled"):
    time.sleep(2); job = requests.get(f"{H3}/v1/jobs/{job['id']}", headers=H).json()
print(job["outputs"][0]["url"])
```

## Webhook
Gateway mem-`POST` JSON job (format sama dengan `GET /v1/jobs/{id}`) ke `webhook_url`, retry 3×.
Header `X-H3-Signature` = HMAC-SHA256(body, `URL_SIGNING_SECRET`). Verifikasi (PHP):
```php
$body = file_get_contents('php://input');
if (!hash_equals(hash_hmac('sha256', $body, getenv('H3_SIGNING_SECRET')), $_SERVER['HTTP_X_H3_SIGNATURE'] ?? '')) { http_response_code(401); exit; }
$job = json_decode($body, true);   // $job['status'], $job['outputs'][0]['url']
```
Unduh & simpan file hasil di storage Anda sendiri bila perlu disimpan > 24 jam (URL bertanda tangan kedaluwarsa).

## Kecepatan (1× RTX PRO 6000 Blackwell, model sudah termuat)
| Tugas | Waktu |
|---|---|
| Video FastH3 5 dtk 640×640 + audio | ±28 dtk (termasuk muat model pertama) |
| Image edit 16 MP + prompt expander | ±21–35 dtk |
| Tips cepat | `megapixels: 1–4`, `prompt_expansion: false`, `resolution: 480p` |

Satu GPU memproses satu job sekaligus; job lain mengantre (`queue_position`).
