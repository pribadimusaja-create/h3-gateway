/**
 * H3 Gateway JS SDK — browser & Node 18+ (fetch bawaan). Tanpa dependensi.
 *
 *   import { H3Client } from "./h3-client.js";
 *   const h3 = new H3Client({ baseUrl: "https://api.domain-anda.com", apiKey: "..." });
 *   // Di browser publik JANGAN taruh apiKey; arahkan baseUrl ke proxy server Anda (integrations/php|node).
 *
 *   const job  = await h3.video({ prompt: "kucing melompat", seconds: 5, aspect_ratio: "16:9" });
 *   const done = await h3.wait(job.id, { onUpdate: j => console.log(j.progress + "%", j.stage) });
 *   console.log(done.outputs[0].url);   // URL bertanda tangan, langsung untuk <video src>
 *
 *   const edit = await h3.imageEdit({ prompt: "Ubah latar <Picture 1> jadi pantai", images: [fileInput.files[0]] });
 */
export class H3Error extends Error {
  constructor(message, status, body) { super(message); this.status = status; this.body = body; }
}

export class H3Client {
  constructor({ baseUrl, apiKey = "", fetchImpl } = {}) {
    if (!baseUrl) throw new Error("baseUrl wajib diisi");
    this.baseUrl = baseUrl.replace(/\/+$/, "");
    this.apiKey = apiKey;
    this._fetch = fetchImpl || globalThis.fetch.bind(globalThis);
  }

  async _req(method, path, { json, form, query } = {}) {
    const url = new URL(this.baseUrl + path);
    Object.entries(query || {}).forEach(([k, v]) => v !== undefined && url.searchParams.set(k, String(v)));
    const headers = {};
    if (this.apiKey) headers["X-API-Key"] = this.apiKey;
    let body;
    if (json) { headers["Content-Type"] = "application/json"; body = JSON.stringify(json); }
    if (form) body = form;
    const res = await this._fetch(url, { method, headers, body });
    const text = await res.text();
    let data; try { data = text ? JSON.parse(text) : {}; } catch { data = { raw: text }; }
    if (!res.ok) throw new H3Error(data.detail || data.error || `HTTP ${res.status}`, res.status, data);
    return data;
  }

  health() { return this._req("GET", "/health"); }
  models() { return this._req("GET", "/v1/models"); }

  /** Teks → video + audio. opts: prompt, seconds(2–15), aspect_ratio, resolution(480p|720p|768p), seed, webhook_url, wait */
  video({ wait, ...opts }) { return this._req("POST", "/v1/video", { json: opts, query: { wait } }); }

  /** Teks → gambar. opts: prompt, aspect_ratio, megapixels(0.25–16), seed, prompt_expansion, webhook_url, wait */
  imageGenerate({ wait, ...opts }) { return this._req("POST", "/v1/image/generate", { json: opts, query: { wait } }); }

  /** Edit gambar. images: File/Blob/Buffer[] (urutan = <Picture N>) dan/atau imageUrls: string[] (http(s) / data URL) */
  imageEdit({ prompt, images = [], imageUrls = [], megapixels, seed, prompt_expansion, webhook_url, wait }) {
    const fd = new FormData();
    fd.append("prompt", prompt);
    images.forEach((img, i) => fd.append("images", img instanceof Blob ? img : new Blob([img]), img.name || `image${i + 1}.png`));
    if (imageUrls.length) fd.append("image_urls", JSON.stringify(imageUrls));
    if (megapixels != null) fd.append("megapixels", String(megapixels));
    if (seed != null) fd.append("seed", String(seed));
    if (prompt_expansion != null) fd.append("prompt_expansion", String(prompt_expansion));
    if (webhook_url) fd.append("webhook_url", webhook_url);
    return this._req("POST", "/v1/image/edit", { form: fd, query: { wait } });
  }

  job(id) { return this._req("GET", `/v1/jobs/${encodeURIComponent(id)}`); }
  jobs(limit = 50) { return this._req("GET", "/v1/jobs", { query: { limit } }); }
  cancel(id) { return this._req("DELETE", `/v1/jobs/${encodeURIComponent(id)}`); }

  /** Poll sampai completed/failed/cancelled. */
  async wait(id, { interval = 2000, timeout = 30 * 60 * 1000, onUpdate } = {}) {
    const t0 = Date.now();
    for (;;) {
      const j = await this.job(id);
      onUpdate && onUpdate(j);
      if (["completed", "failed", "cancelled"].includes(j.status)) {
        if (j.status === "failed") throw new H3Error(j.error || "job gagal", 500, j);
        return j;
      }
      if (Date.now() - t0 > timeout) throw new H3Error("timeout menunggu job", 408, j);
      await new Promise(r => setTimeout(r, interval));
    }
  }
}

if (typeof window !== "undefined") window.H3Client = H3Client;
export default H3Client;
