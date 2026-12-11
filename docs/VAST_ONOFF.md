# Menyalakan & mematikan server GPU (Vast.ai) dari web Genexa

Panduan ini untuk backend web Genexa: menyalakan instance Vast.ai sebelum generate,
menunggu gateway `https://api.genexa.io` siap, lalu mematikannya lagi saat menganggur
supaya biaya GPU tidak berjalan terus.

> **Prasyarat di server:** layanan (ComfyUI, gateway, tunnel) harus menyala otomatis
> setiap instance di-Start. Tanpa itu, `api.genexa.io` tidak akan merespons setelah Start.

---

## 1. Konfigurasi

Simpan di environment backend Genexa (jangan di frontend, jangan di Git):

```env
VAST_API_KEY=xxxxxxxx               # dari https://cloud.vast.ai/manage-keys/ → +New
VAST_INSTANCE_ID=65238778           # ID instance di halaman Instances Vast
H3_API_BASE=https://api.genexa.io
H3_API_KEY=xxxxxxxx                 # GATEWAY_API_KEYS di .env server
H3_IDLE_STOP_MINUTES=15             # matikan otomatis setelah X menit tanpa job
```

Buat API key Vast dengan izin seminimal mungkin (kelola instance saja).

---

## 2. Endpoint Vast.ai yang dipakai

Semua request memakai header:

```
Authorization: Bearer $VAST_API_KEY
Content-Type: application/json
```

| Aksi | Method & URL | Body |
|---|---|---|
| Start | `PUT https://console.vast.ai/api/v0/instances/{id}/` | `{"state":"running"}` |
| Stop | `PUT https://console.vast.ai/api/v0/instances/{id}/` | `{"state":"stopped"}` |
| Status | `GET https://console.vast.ai/api/v0/instances/{id}/` | – |

Field status yang penting dari respons `GET`:

| Field | Arti |
|---|---|
| `actual_status` | kondisi container sekarang (`running`, `loading`, `created`, `exited`, `offline`, …) |
| `intended_status` | status yang diminta (`running` / `stopped`) |
| `cur_state` | alokasi GPU (`running`, `stopped`, `unloaded`) |

Contoh curl:

```bash
# Start
curl -X PUT "https://console.vast.ai/api/v0/instances/$VAST_INSTANCE_ID/" \
  -H "Authorization: Bearer $VAST_API_KEY" -H "Content-Type: application/json" \
  -d '{"state":"running"}'

# Stop
curl -X PUT "https://console.vast.ai/api/v0/instances/$VAST_INSTANCE_ID/" \
  -H "Authorization: Bearer $VAST_API_KEY" -H "Content-Type: application/json" \
  -d '{"state":"stopped"}'

# Status
curl "https://console.vast.ai/api/v0/instances/$VAST_INSTANCE_ID/" \
  -H "Authorization: Bearer $VAST_API_KEY"
```

> Vast membatasi frekuensi request (error `API requests too frequent`).
> Polling status cukup tiap **5 detik**, jangan lebih cepat dari 1 detik.

---

## 3. Alur yang disarankan

```
User klik Generate
   │
   ├─ GET api.genexa.io/health  ── 200 + ready:true ──► kirim job (langsung)
   │
   └─ gagal / 503 / timeout
        │
        ├─ PUT Vast {"state":"running"}            (sekali saja, pakai lock)
        ├─ tampilkan "Menyalakan server… (1–3 menit)"
        ├─ poll GET api.genexa.io/health tiap 5 dtk  (maks 6 menit)
        │     └─ ready:true ──► kirim job
        └─ timeout ──► cek status Vast:
              - masih "scheduling"/"created" → "GPU sedang dipakai pihak lain, coba lagi nanti"
              - "exited"/"offline"            → "Server bermasalah", beri tahu admin
```

Mematikan otomatis (cron di backend Genexa, misalnya tiap 5 menit):

```
jika (sekarang - waktu job terakhir) > H3_IDLE_STOP_MINUTES
   dan GET api.genexa.io/health → queue == 0
   → PUT Vast {"state":"stopped"}
```

`/health` publik membalas `{"status":"ok","ready":true,"queue":0}`, atau HTTP 503 saat belum siap.
Selalu cek `queue == 0` sebelum Stop agar job yang sedang berjalan tidak terputus.

---

## 4. Contoh kode Node.js (backend)

```js
// vast-power.mjs — Node 18+
const VAST = "https://console.vast.ai/api/v0/instances";
const { VAST_API_KEY, VAST_INSTANCE_ID, H3_API_BASE } = process.env;
const IDLE_MIN = Number(process.env.H3_IDLE_STOP_MINUTES || 15);

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let starting = null;          // lock: cegah Start dobel
let lastJobAt = Date.now();   // panggil markJob() setiap kirim job

async function vast(method, body) {
  const res = await fetch(`${VAST}/${VAST_INSTANCE_ID}/`, {
    method,
    headers: { Authorization: `Bearer ${VAST_API_KEY}`, "Content-Type": "application/json" },
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) throw new Error(`Vast ${method} ${res.status}: ${await res.text()}`);
  return res.json();
}

export async function vastStatus() {
  const data = await vast("GET");
  const i = data.instances ?? data.instance ?? data;
  return { actual: i.actual_status, intended: i.intended_status, state: i.cur_state };
}

export async function health() {
  try {
    const res = await fetch(`${H3_API_BASE}/health`, { signal: AbortSignal.timeout(8000) });
    if (!res.ok) return { ready: false };
    return await res.json(); // { status, ready, queue }
  } catch {
    return { ready: false };
  }
}

export function ensureRunning({ timeoutMs = 6 * 60_000, onWait } = {}) {
  if (starting) return starting;
  starting = (async () => {
    if ((await health()).ready) return true;
    await vast("PUT", { state: "running" });
    const until = Date.now() + timeoutMs;
    while (Date.now() < until) {
      await sleep(5000);
      if ((await health()).ready) return true;
      onWait?.(await vastStatus().catch(() => null));
    }
    const s = await vastStatus().catch(() => ({}));
    throw new Error(`Server belum siap (status Vast: ${s.actual ?? "?"})`);
  })().finally(() => { starting = null; });
  return starting;
}

export function markJob() { lastJobAt = Date.now(); }

export async function stopIfIdle() {
  if (Date.now() - lastJobAt < IDLE_MIN * 60_000) return "busy-recent";
  const h = await health();
  if (h.ready && h.queue > 0) return "queue-not-empty";
  const s = await vastStatus();
  if (s.intended === "stopped") return "already-stopped";
  await vast("PUT", { state: "stopped" });
  return "stopped";
}

// Contoh pemakaian:
//   await ensureRunning({ onWait: (s) => console.log("menunggu…", s?.actual) });
//   markJob();  // lalu kirim job ke H3_API_BASE/v1/video dst.
//   setInterval(() => stopIfIdle().then(console.log).catch(console.error), 5 * 60_000);
```

> `lastJobAt` di atas disimpan di memori. Kalau backend punya beberapa proses/server,
> simpan waktu job terakhir di database atau Redis.

---

## 5. Contoh kode PHP (backend)

```php
<?php
// vast_power.php
function vast_req(string $method, ?array $body = null): array {
    $id  = getenv('VAST_INSTANCE_ID');
    $ch  = curl_init("https://console.vast.ai/api/v0/instances/$id/");
    curl_setopt_array($ch, [
        CURLOPT_CUSTOMREQUEST  => $method,
        CURLOPT_RETURNTRANSFER => true,
        CURLOPT_TIMEOUT        => 20,
        CURLOPT_HTTPHEADER     => [
            'Authorization: Bearer ' . getenv('VAST_API_KEY'),
            'Content-Type: application/json',
        ],
        CURLOPT_POSTFIELDS     => $body ? json_encode($body) : null,
    ]);
    $out  = curl_exec($ch);
    $code = curl_getinfo($ch, CURLINFO_HTTP_CODE);
    curl_close($ch);
    if ($code >= 300) throw new RuntimeException("Vast $method $code: $out");
    return json_decode($out, true) ?? [];
}

function vast_start(): void { vast_req('PUT', ['state' => 'running']); }
function vast_stop(): void  { vast_req('PUT', ['state' => 'stopped']); }

function vast_status(): array {
    $d = vast_req('GET');
    $i = $d['instances'] ?? $d['instance'] ?? $d;
    return ['actual' => $i['actual_status'] ?? null, 'intended' => $i['intended_status'] ?? null];
}

function h3_health(): array {
    $ch = curl_init(rtrim(getenv('H3_API_BASE'), '/') . '/health');
    curl_setopt_array($ch, [CURLOPT_RETURNTRANSFER => true, CURLOPT_TIMEOUT => 8]);
    $out  = curl_exec($ch);
    $code = curl_getinfo($ch, CURLINFO_HTTP_CODE);
    curl_close($ch);
    return $code === 200 ? (json_decode($out, true) ?? ['ready' => false]) : ['ready' => false];
}
```

Di PHP, jangan menunggu server menyala di dalam satu request web (bisa 1–3 menit).
Lebih baik:

1. Endpoint `POST /server/start` memanggil `vast_start()` lalu langsung membalas `{"starting":true}`.
2. Frontend polling `GET /server/status` (memanggil `h3_health()`) tiap 5 detik.
3. Setelah `ready:true`, frontend mengirim job.
4. Cron tiap 5 menit menjalankan logika `stopIfIdle` (cek waktu job terakhir di database dan `queue == 0`, lalu `vast_stop()`).

---

## 6. Hal yang perlu diketahui

- **Biaya:** saat Stop, biaya GPU berhenti, tapi biaya penyimpanan disk tetap berjalan (jauh lebih kecil). Destroy menghapus semua data dan model.
- **Start bisa gagal:** GPU mesin itu bisa disewa orang lain selama instance berhenti. Instance lalu tertahan di status "Scheduling". Tampilkan pesan yang jelas ke user.
- **Waktu siap:** perkiraan 1–3 menit sampai `/health` ready. Job pertama setelah Start lebih lambat karena model dimuat ke GPU.
- **File hasil generate** di server bersifat sementara. Web Genexa harus mengunduh dan menyimpan hasilnya sendiri segera setelah job selesai.
- **Keamanan:** `VAST_API_KEY` bisa menyalakan/mematikan (dan tergantung izinnya, menghapus) instance. Simpan hanya di server, dan ganti segera jika bocor.
