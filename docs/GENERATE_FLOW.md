# Proses generate & mengambil hasil (untuk backend web Genexa)

Panduan ini menjelaskan alur lengkap dari backend Genexa ke gateway H3:
mengirim job (video, gambar, edit gambar), memantau progres, lalu mengunduh hasil
dan menyimpannya di penyimpanan Genexa sendiri.

File hasil di server GPU hanya **sementara**. Web Genexa wajib mengunduh dan menyimpan
hasilnya segera setelah job selesai.

---

## 1. Konfigurasi

```env
H3_API_BASE=https://api.genexa.io
H3_API_KEY=xxxxxxxx          # salah satu GATEWAY_API_KEYS di .env server
H3_SIGNING_SECRET=xxxxxxxx   # URL_SIGNING_SECRET di .env server (untuk verifikasi webhook)
```

Semua request (kecuali `/health` dan link file) memakai header:

```
X-API-Key: <H3_API_KEY>
```

Panggil gateway **hanya dari backend**. Browser user berbicara ke backend Genexa,
bukan langsung ke `api.genexa.io`, supaya API key tidak bocor.

---

## 2. Gambaran alur

```
Browser user ──► Backend Genexa ──► api.genexa.io (gateway) ──► GPU
                     │
 1. (opsional) pastikan server menyala → lihat docs/VAST_ONOFF.md
 2. POST /v1/video | /v1/image/generate | /v1/image/edit   → dapat job id (HTTP 202)
 3. simpan job id di database (status: pending)
 4. pantau: polling GET /v1/jobs/{id}  ATAU  terima webhook
 5. status "completed" → unduh outputs[].url → simpan di storage Genexa
 6. update database (status: done, url file milik Genexa) → tampilkan ke user
```

---

## 3. Mengirim job

Semua endpoint membalas **HTTP 202** dengan objek job (lihat bagian 4).
Tambahkan `webhook_url` bila ingin diberi tahu otomatis saat selesai.

### 3.1 Video dari teks — `POST /v1/video` (JSON)

| Field | Tipe | Default | Keterangan |
|---|---|---|---|
| `prompt` | string | wajib | adegan, gerakan kamera, suara, dialog (maks 12.000 karakter) |
| `seconds` | angka 2–15 | 5 | durasi video |
| `aspect_ratio` | string | `16:9` | daftar lengkap dari `GET /v1/models` |
| `resolution` | `480p` / `720p` / `768p` | `480p` | 768p = kualitas tertinggi |
| `model` | `sulphur3_turbo` / `sulphur3` / `fasth3` | Sulphur-3 Turbo | opsional, tidak perlu dikirim. `fasth3` tercepat; `sulphur3_turbo` dan `sulphur3` memakai model Sulphur-3 (lebih lama; lihat API.md) |
| `seed` | int | acak | sama seed + sama prompt = hasil mirip |
| `webhook_url` | URL | – | opsional |

```bash
curl -X POST "$H3_API_BASE/v1/video" \
  -H "X-API-Key: $H3_API_KEY" -H "Content-Type: application/json" \
  -d '{"prompt":"Kucing oranye melompat ke sofa, suara dengkuran lembut","seconds":5,"aspect_ratio":"9:16","resolution":"720p"}'
```

Hasil: file `.mp4` (video + audio stereo).

### 3.2 Gambar dari teks — `POST /v1/image/generate` (JSON)

| Field | Tipe | Default | Keterangan |
|---|---|---|---|
| `prompt` | string | wajib | deskripsi gambar |
| `aspect_ratio` | string | `1:1` | daftar dari `GET /v1/models` |
| `megapixels` | 0.25–16 | 4 | 1–4 cukup untuk web; 16 jauh lebih lama |
| `seed` | int | acak | |
| `prompt_expansion` | bool | `true` | prompt diperkaya otomatis (lebih bagus, +10–20 detik) |
| `webhook_url` | URL | – | opsional |

### 3.3 Edit gambar — `POST /v1/image/edit` (multipart/form-data)

| Field | Keterangan |
|---|---|
| `prompt` | instruksi. Rujuk gambar dengan `<Picture 1>`, `<Picture 2>`, … |
| `images` | file gambar, boleh diulang (urutan = nomor Picture), 1–9 gambar, maks 30 MB per file |
| `image_urls` | alternatif `images`: JSON array atau satu per baris, berisi URL `https://…` atau `data:image/png;base64,…` |
| `megapixels` | 0.25–16 (default 4) |
| `seed`, `prompt_expansion`, `webhook_url` | opsional |

```bash
curl -X POST "$H3_API_BASE/v1/image/edit" -H "X-API-Key: $H3_API_KEY" \
  -F "prompt=Pakaikan jaket dari <Picture 2> ke orang di <Picture 1>" \
  -F images=@orang.jpg -F images=@jaket.jpg -F megapixels=2
```

Kalau gambar user sudah ada di storage Genexa, kirim saja URL-nya lewat `image_urls`
(server GPU yang mengunduhnya), tidak perlu upload ulang:

```bash
curl -X POST "$H3_API_BASE/v1/image/edit" -H "X-API-Key: $H3_API_KEY" \
  --form-string 'prompt=Ubah latar <Picture 1> menjadi pantai saat senja' \
  --form-string 'image_urls=["https://genexa.io/uploads/abc.jpg"]'
```

---

## 4. Objek job & status

Contoh respons (`POST …` maupun `GET /v1/jobs/{id}`):

```json
{
  "id": "video_3f9c2a7d1e4b5a6c8d90",
  "type": "video",
  "status": "running",
  "progress": 58,
  "stage": "Sampling 5/8",
  "eta_s": 12,
  "queue_position": null,
  "created_at": 1765430000,
  "started_at": 1765430003,
  "completed_at": null,
  "duration_s": null,
  "params": {"prompt": "…", "seconds": 5, "aspect_ratio": "9:16", "resolution": "720p", "seed": 123456},
  "error": null,
  "outputs": []
}
```

Urutan status:

```
pending → queued → running → completed
                           ↘ failed      (lihat field "error")
                           ↘ cancelled   (dibatalkan lewat DELETE)
```

| Field | Arti |
|---|---|
| `progress` | 0–100, selalu naik, 100 saat selesai. Pakai untuk progress bar |
| `stage` | teks tahap: `Menunggu antrean`, `Memuat model`, `Prompt expander 62%`, `Encode prompt`, `Sampling n/N`, `Decode`, `Selesai` |
| `eta_s` | perkiraan sisa detik (muncul setelah ±5%) |
| `queue_position` | posisi di antrean bila GPU sedang mengerjakan job lain |
| `params.seed` | seed yang dipakai. Simpan bila user ingin "generate ulang yang mirip" |

Setelah `completed`, `outputs` berisi:

```json
"outputs": [
  {
    "file": "video_3f9c2a7d1e4b5a6c8d90_0.mp4",
    "mime": "video/mp4",
    "bytes": 4821337,
    "storage": "local",
    "url": "https://api.genexa.io/files/video_3f9c2a7d1e4b5a6c8d90_0.mp4?exp=1765516400&sig=…"
  }
]
```

`url` sudah bertanda tangan: bisa dibuka tanpa API key, berlaku **24 jam**.
Setiap `GET /v1/jobs/{id}` membuat URL baru, jadi kalau URL lama kedaluwarsa cukup ambil ulang job-nya
(selama file masih ada di server).

---

## 5. Tiga cara menunggu hasil

| Cara | Kapan dipakai |
|---|---|
| **Polling** `GET /v1/jobs/{id}` tiap 2 detik | paling sederhana, cocok untuk progress bar |
| **Webhook** (`webhook_url`) | backend tidak perlu menunggu; gateway memberi tahu saat selesai/gagal |
| **`?wait=true`** | request menunggu sampai selesai. Hanya untuk tes/skrip: video bisa >1 menit dan koneksi HTTP bisa putus |

Rekomendasi Genexa: **webhook untuk menyimpan hasil**, ditambah **polling ringan dari browser**
(lewat backend Genexa) hanya untuk menampilkan progres. Kalau webhook gagal terkirim
(gateway mencoba 3×), cron cadangan mengecek job yang masih `pending/running` di database.

### Verifikasi webhook

Gateway mengirim `POST` berisi JSON job (sama dengan `GET /v1/jobs/{id}`), dengan header
`X-H3-Signature` = HMAC-SHA256(body mentah, `H3_SIGNING_SECRET`), hex.

---

## 6. Contoh Node.js (backend)

```js
// h3-jobs.mjs — Node 18+
import { writeFile } from "node:fs/promises";
import crypto from "node:crypto";

const { H3_API_BASE, H3_API_KEY, H3_SIGNING_SECRET } = process.env;
const H = { "X-API-Key": H3_API_KEY };

async function h3(path, init = {}) {
  const res = await fetch(`${H3_API_BASE}${path}`, { ...init, headers: { ...H, ...init.headers } });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw Object.assign(new Error(body.detail || `H3 ${res.status}`), { status: res.status });
  return body;
}

// --- kirim job
export const createVideo = (p) =>
  h3("/v1/video", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(p) });

export const createImage = (p) =>
  h3("/v1/image/generate", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(p) });

export function editImage({ prompt, files = [], imageUrls = [], ...opt }) {
  const fd = new FormData();
  fd.append("prompt", prompt);
  for (const f of files) fd.append("images", new Blob([f.data], { type: f.type }), f.name); // Buffer → Blob
  if (imageUrls.length) fd.append("image_urls", JSON.stringify(imageUrls));
  for (const [k, v] of Object.entries(opt)) if (v != null) fd.append(k, String(v));
  return h3("/v1/image/edit", { method: "POST", body: fd });
}

export const getJob = (id) => h3(`/v1/jobs/${id}`);
export const cancelJob = (id) => h3(`/v1/jobs/${id}`, { method: "DELETE" });

// --- tunggu (polling)
export async function waitJob(id, { onUpdate, intervalMs = 2000, timeoutMs = 30 * 60_000 } = {}) {
  const until = Date.now() + timeoutMs;
  for (;;) {
    const job = await getJob(id);
    onUpdate?.(job);
    if (["completed", "failed", "cancelled"].includes(job.status)) return job;
    if (Date.now() > until) throw new Error("timeout menunggu job");
    await new Promise((r) => setTimeout(r, intervalMs));
  }
}

// --- unduh hasil lalu simpan ke storage Genexa (contoh: disk lokal; ganti dengan S3/R2/dll.)
export async function saveOutputs(job, dir = "./storage/h3") {
  const saved = [];
  for (const o of job.outputs) {
    const res = await fetch(o.url);
    if (!res.ok) throw new Error(`unduh gagal ${res.status}`);
    const buf = Buffer.from(await res.arrayBuffer());
    const path = `${dir}/${o.file}`;
    await writeFile(path, buf);
    saved.push({ path, mime: o.mime, bytes: buf.length });
  }
  return saved;
}

// --- verifikasi webhook (pakai body mentah, sebelum JSON.parse)
export function verifyWebhook(rawBody, signature) {
  const expected = crypto.createHmac("sha256", H3_SIGNING_SECRET).update(rawBody).digest("hex");
  return signature && expected.length === signature.length &&
    crypto.timingSafeEqual(Buffer.from(expected), Buffer.from(signature));
}
```

Contoh pemakaian dengan Express:

```js
import express from "express";
import { createVideo, getJob, saveOutputs, verifyWebhook } from "./h3-jobs.mjs";
const app = express();

// user klik Generate
app.post("/api/generate/video", express.json(), async (req, res) => {
  try {
    const job = await createVideo({
      prompt: req.body.prompt, seconds: 5, resolution: "720p", aspect_ratio: "9:16",
      webhook_url: "https://genexa.io/api/h3/webhook",
    });
    // db.insert({ job_id: job.id, user_id: req.user.id, status: job.status, type: "video" })
    res.status(202).json({ id: job.id });
  } catch (e) {
    res.status(e.status === 503 ? 503 : 502).json({ error: e.message });
  }
});

// browser menanyakan progres (jangan teruskan url file mentah bila tak perlu)
app.get("/api/generate/:id", async (req, res) => {
  const j = await getJob(req.params.id);
  res.json({ status: j.status, progress: j.progress, stage: j.stage, eta_s: j.eta_s, error: j.error });
});

// webhook dari gateway
app.post("/api/h3/webhook", express.raw({ type: "application/json" }), async (req, res) => {
  if (!verifyWebhook(req.body, req.get("X-H3-Signature"))) return res.sendStatus(401);
  const job = JSON.parse(req.body.toString());
  res.sendStatus(200);                       // balas cepat, proses setelahnya
  if (job.status === "completed") {
    const files = await saveOutputs(job);    // simpan permanen di storage Genexa
    // db.update(job.id, { status: "done", files })
  } else {
    // db.update(job.id, { status: job.status, error: job.error })
  }
});
```

---

## 7. Contoh PHP (backend)

```php
<?php
// h3.php
function h3(string $method, string $path, $body = null, bool $json = true): array {
    $ch = curl_init(rtrim(getenv('H3_API_BASE'), '/') . $path);
    $headers = ['X-API-Key: ' . getenv('H3_API_KEY')];
    if ($body !== null && $json) { $headers[] = 'Content-Type: application/json'; $body = json_encode($body); }
    curl_setopt_array($ch, [
        CURLOPT_CUSTOMREQUEST => $method, CURLOPT_RETURNTRANSFER => true, CURLOPT_TIMEOUT => 60,
        CURLOPT_HTTPHEADER => $headers, CURLOPT_POSTFIELDS => $body,
    ]);
    $out = curl_exec($ch);
    $code = curl_getinfo($ch, CURLINFO_HTTP_CODE);
    curl_close($ch);
    $data = json_decode($out, true) ?? [];
    if ($code >= 400) throw new RuntimeException($data['detail'] ?? "H3 HTTP $code", $code);
    return $data;
}

// Kirim job
$job = h3('POST', '/v1/video', [
    'prompt' => 'Hujan di Jakarta malam hari, lampu kota memantul di jalan',
    'seconds' => 5, 'resolution' => '720p', 'aspect_ratio' => '16:9',
    'webhook_url' => 'https://genexa.io/h3-webhook.php',
]);
// simpan $job['id'] di database

// Edit gambar (multipart, upload file)
$job = h3('POST', '/v1/image/edit', [
    'prompt'    => 'Ubah latar <Picture 1> menjadi pantai saat senja',
    'images[0]' => new CURLFile('/path/foto.jpg', 'image/jpeg'),
    'megapixels' => '2',
], false);

// Cek status
$job = h3('GET', '/v1/jobs/' . urlencode($jobId));

// Unduh hasil ke storage Genexa
function h3_save_outputs(array $job, string $dir): array {
    $saved = [];
    foreach ($job['outputs'] as $o) {
        $dest = rtrim($dir, '/') . '/' . basename($o['file']);
        $fp = fopen($dest, 'wb');
        $ch = curl_init($o['url']);
        curl_setopt_array($ch, [CURLOPT_FILE => $fp, CURLOPT_FOLLOWLOCATION => true, CURLOPT_TIMEOUT => 300]);
        $ok = curl_exec($ch) && curl_getinfo($ch, CURLINFO_HTTP_CODE) === 200;
        curl_close($ch); fclose($fp);
        if (!$ok) { @unlink($dest); throw new RuntimeException("unduh gagal: {$o['file']}"); }
        $saved[] = ['path' => $dest, 'mime' => $o['mime']];
    }
    return $saved;
}
```

Webhook (`h3-webhook.php`):

```php
<?php
require 'h3.php';
$body = file_get_contents('php://input');
$sig  = $_SERVER['HTTP_X_H3_SIGNATURE'] ?? '';
if (!hash_equals(hash_hmac('sha256', $body, getenv('H3_SIGNING_SECRET')), $sig)) {
    http_response_code(401); exit;
}
$job = json_decode($body, true);
http_response_code(200);
if ($job['status'] === 'completed') {
    $files = h3_save_outputs($job, __DIR__ . '/storage/h3');
    // UPDATE generations SET status='done', files=? WHERE job_id=?
} else {
    // UPDATE generations SET status=?, error=? WHERE job_id=?
}
```

> Di PHP, jangan menunggu job selesai di dalam request user (video bisa >1 menit).
> Simpan job id, kembalikan respons cepat, lalu biarkan webhook/cron yang menyimpan hasil.

---

## 8. Tabel database yang disarankan

```sql
CREATE TABLE generations (
  id          BIGINT PRIMARY KEY AUTO_INCREMENT,
  user_id     BIGINT NOT NULL,
  job_id      VARCHAR(64) NOT NULL UNIQUE,   -- id dari gateway
  type        VARCHAR(16) NOT NULL,          -- video | image | image_edit
  prompt      TEXT,
  seed        BIGINT,
  status      VARCHAR(16) NOT NULL,          -- pending | running | done | failed | cancelled
  error       TEXT,
  files       JSON,                          -- lokasi file di storage Genexa
  created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  finished_at TIMESTAMP NULL
);
```

Cron cadangan (tiap 1–2 menit): ambil baris `status IN ('pending','running')` yang lebih tua dari
1 menit, panggil `GET /v1/jobs/{job_id}`, lalu proses sama seperti webhook. Ini menangani webhook yang
tidak sampai.

---

## 9. Kode error

| HTTP | Arti | Tindakan |
|---|---|---|
| 400 | parameter salah (mis. `aspect_ratio` tidak didukung, jumlah gambar bukan 1–9) | perbaiki input; pesan ada di `detail` |
| 401 | API key salah/kosong | cek `H3_API_KEY` |
| 404 | job tidak ditemukan | id salah, atau job milik API key lain |
| 413 | file gambar > 30 MB | kecilkan gambar |
| 422 | format body salah (field wajib hilang, tipe salah) | cek JSON/form |
| 503 | server belum siap / workflow belum terpasang | nyalakan server & tunggu `/health` ready (lihat `VAST_ONOFF.md`) |
| 502/504 / koneksi gagal | server GPU mati atau tunnel terputus | cek `/health`, nyalakan server |
| job `failed` | error saat proses (lihat `error`); juga terjadi bila gateway restart saat job berjalan | tawarkan "coba lagi" ke user |

---

## 10. Tips

- Satu GPU mengerjakan **satu job sekaligus**; job lain mengantre (`queue_position`). Tampilkan posisi antrean ke user.
- Perkiraan waktu (model sudah termuat): video 5 detik 720p ±30–60 detik; gambar 4 MP ±20–40 detik. Job pertama setelah server menyala lebih lama.
- Untuk hasil lebih cepat: `megapixels` 1–4, `prompt_expansion: false`, `resolution: 480p`.
- Batalkan job yang ditinggal user dengan `DELETE /v1/jobs/{id}` agar antrean tidak tertahan.
- Unduh hasil **segera**. Link file berlaku 24 jam, dan file di server GPU bisa dibersihkan kapan saja.
- Dokumentasi interaktif semua endpoint: `https://api.genexa.io/docs`.
