// H3 Studio — logika UI (Alpine.js). Memakai SDK h3-client.js.
import { H3Client } from "./h3-client.js";

const LS = {
  get(k, d) { try { const v = localStorage.getItem(k); return v == null ? d : JSON.parse(v); } catch { return d; } },
  set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* mode privat */ } },
};
const LIVE = ["pending", "queued", "running"];

const COPY = {
  video: {
    title: "Video dengan suara",
    lede: "Satu prompt menghasilkan gambar bergerak dan audio stereo sekaligus.",
    promptLabel: "Ceritakan adegannya",
    placeholder: "Siapa atau apa yang terlihat, apa yang terjadi, bagaimana kamera bergerak, dan suara apa yang terdengar.",
    cta: "Buat video", note: "Sekitar 30 detik untuk video 5 detik.",
    starters: [
      { label: "Kopi pagi", text: "Close-up tangan menuang susu ke kopi di gelas kaca, uap tipis naik, cahaya pagi dari jendela. Kamera perlahan mendekat. Terdengar dentingan sendok dan suara burung di luar." },
      { label: "Hujan kota", text: "Jalan Jakarta di malam hujan, lampu kendaraan memantul di aspal basah, seorang pengendara ojek berhenti di lampu merah. Kamera bergeser pelan dari kiri ke kanan. Suara hujan deras dan klakson jauh." },
      { label: "Iklan produk", text: "Sepatu lari putih berputar pelan di atas meja putar, latar studio gradasi biru, kilau cahaya menyapu permukaan. Musik elektronik ringan dan bunyi whoosh saat sepatu berhenti." },
    ],
  },
  edit: {
    title: "Edit gambar dengan kalimat",
    lede: "Unggah gambar, lalu jelaskan perubahan yang diinginkan. Bagian yang tidak disebut tetap dipertahankan.",
    promptLabel: "Instruksi edit",
    placeholder: "Contoh: Ganti latar <Picture 1> menjadi pantai saat senja. Pertahankan wajah, pose, dan pakaian.",
    cta: "Edit gambar", note: "Sekitar 20 sampai 40 detik, tergantung ukuran.",
    starters: [
      { label: "Ganti latar", text: "Ganti latar <Picture 1> menjadi studio putih bersih dengan bayangan lembut. Pertahankan objek utama apa adanya." },
      { label: "Pakaikan produk", text: "Pakaikan jaket dari <Picture 2> ke orang di <Picture 1>. Pertahankan wajah, pose, dan latar <Picture 1>." },
      { label: "Ubah suasana", text: "Ubah suasana <Picture 1> menjadi malam bersalju dengan lampu hangat. Pertahankan semua teks dan komposisi." },
    ],
  },
  image: {
    title: "Gambar dari teks",
    lede: "Poster, foto produk, ilustrasi, termasuk tulisan di dalam gambar.",
    promptLabel: "Deskripsi gambar",
    placeholder: "Objek, gaya, cahaya, warna, dan tulisan yang harus muncul (pakai tanda kutip).",
    cta: "Buat gambar", note: "Sekitar 20 sampai 60 detik, tergantung ukuran.",
    starters: [
      { label: "Poster promo", text: "Poster promo kopi susu gula aren, gelas berembun di meja kayu, cahaya pagi hangat, tulisan besar 'KOPI PAGI' dan 'Diskon 20%' di bawahnya." },
      { label: "Foto produk", text: "Foto produk botol serum kaca bening di atas batu basah, latar hijau daun buram, tetesan air, pencahayaan studio lembut." },
      { label: "Ilustrasi", text: "Ilustrasi datar warna cerah: pasar tradisional pagi hari, pedagang sayur dan pembeli, gaya buku cerita anak." },
    ],
  },
};
const AR_NAMES = { "16:9": "16:9 lanskap", "9:16": "9:16 potret", "1:1": "1:1 persegi", "4:3": "4:3", "3:4": "3:4", "21:9": "21:9 sinema", "3:2": "3:2", "2:3": "2:3" };

window.studio = () => ({
  mode: "video",
  copy: COPY,
  form: { prompt: "", seconds: 5, resolution: "768p", aspect_ratio: "16:9", megapixels: 4, seed: "", prompt_expansion: true },
  refs: [], dragOver: false, busy: false, error: "", toast: "",
  jobs: [], aspectRatios: ["16:9", "9:16", "1:1", "4:3", "3:4", "21:9"],
  health: { ok: false, checked: false, text: "Menghubungkan" },
  cfg: { url: "", key: "" }, cfgDraft: { url: "", key: "" }, settingsOpen: false,
  api: null, tick: 0,

  init() {
    const fromServer = location.pathname.startsWith("/app") ? location.origin : "";
    this.cfg = { url: LS.get("h3.url", window.H3_API_URL || fromServer), key: LS.get("h3.key", window.H3_API_KEY || "") };
    this.jobs = LS.get("h3.jobs", []);
    setInterval(() => this.tick++, 1000);
    this.connect();
  },

  connect() {
    if (!this.cfg.url) { this.health = { ok: false, checked: true, text: "Alamat API belum diatur" }; this.openSettings(); return; }
    this.api = new H3Client({ baseUrl: this.cfg.url, apiKey: this.cfg.key });
    this.api.health().then(h => {
      const ok = h.gateway === "ok" && !String(h.comfyui || "").startsWith("down");
      const q = (h.queue_running || 0) + (h.queue_pending || 0);
      this.health = { ok, checked: true, text: ok ? `${h.gpu || "GPU"} siap${q ? `, ${q} di antrean` : ""}` : "Server GPU belum siap" };
    }).catch(() => { this.health = { ok: false, checked: true, text: "Tidak bisa terhubung" }; });
    this.api.models().then(m => { if (m.aspect_ratios?.length) this.aspectRatios = m.aspect_ratios; })
      .catch(e => { if (e.status === 401) this.flash("API key salah atau belum diisi. Buka Pengaturan."); });
    this.jobs.filter(j => LIVE.includes(j.status)).forEach(j => this.follow(j.id));
  },

  setMode(m) {
    this.mode = m; this.error = "";
    if (m === "image" && this.form.aspect_ratio === "16:9") this.form.aspect_ratio = "1:1";
    if (m === "video" && this.form.aspect_ratio === "1:1") this.form.aspect_ratio = "16:9";
  },
  arLabel(a) { return AR_NAMES[a] || a; },

  addFiles(list) {
    [...list].filter(f => f.type.startsWith("image/")).forEach(f => {
      if (this.refs.length < 9) this.refs.push({ id: crypto.randomUUID(), file: f, preview: URL.createObjectURL(f) });
    });
  },
  removeRef(i) { URL.revokeObjectURL(this.refs[i].preview); this.refs.splice(i, 1); },

  async submit() {
    this.error = ""; this.busy = true;
    const f = this.form, seed = f.seed === "" || f.seed == null ? undefined : Number(f.seed);
    try {
      let job;
      if (this.mode === "video") {
        job = await this.api.video({ prompt: f.prompt, seconds: f.seconds, resolution: f.resolution, aspect_ratio: f.aspect_ratio, seed });
      } else if (this.mode === "edit") {
        if (!this.refs.length) throw new Error("Tambahkan minimal satu gambar referensi.");
        job = await this.api.imageEdit({ prompt: f.prompt, images: this.refs.map(r => r.file), megapixels: f.megapixels, seed, prompt_expansion: f.prompt_expansion });
      } else {
        job = await this.api.imageGenerate({ prompt: f.prompt, aspect_ratio: f.aspect_ratio, megapixels: f.megapixels, seed, prompt_expansion: f.prompt_expansion });
      }
      job._t0 = Date.now();
      this.upsert(job); this.follow(job.id);
    } catch (e) {
      const d = e.body?.detail;
      this.error = Array.isArray(d) ? d.map(x => `${x.loc?.slice(-1)[0]}: ${x.msg}`).join("\n") : (d || e.message);
    } finally { this.busy = false; }
  },

  follow(id) {
    this.api.wait(id, { interval: 1000, onUpdate: j => this.upsert(j) })
      .catch(e => { if (e.body?.id) this.upsert(e.body); else this.upsert({ id, status: "failed", error: e.message }); });
  },
  upsert(j) {
    const i = this.jobs.findIndex(x => x.id === j.id);
    if (i >= 0) this.jobs[i] = { ...this.jobs[i], ...j }; else this.jobs.unshift(j);
    this.jobs = this.jobs.slice(0, 60);
    LS.set("h3.jobs", this.jobs);
  },
  async loadHistory() {
    try { const r = await this.api.jobs(40); r.data.forEach(j => this.upsert(j)); this.jobs.sort((a, b) => b.created_at - a.created_at); this.flash(`${r.data.length} pekerjaan dimuat.`); }
    catch (e) { this.flash(e.message); }
  },
  async cancel(j) { try { this.upsert(await this.api.cancel(j.id)); } catch (e) { this.flash(e.message); } },
  reuse(j) {
    const t = { video: "video", image_edit: "edit", image: "image" }[j.type] || "video";
    this.setMode(t); this.form.prompt = j.params?.prompt || "";
    if (j.params?.aspect_ratio) this.form.aspect_ratio = j.params.aspect_ratio;
    window.scrollTo({ top: 0, behavior: "smooth" });
  },
  async editThis(j) {
    try {
      const blob = await (await fetch(this.out(j).url)).blob();
      this.setMode("edit"); this.refs = [];
      this.addFiles([new File([blob], `${j.id}.png`, { type: blob.type || "image/png" })]);
      this.form.prompt = ""; window.scrollTo({ top: 0, behavior: "smooth" });
      this.flash("Gambar dipasang sebagai Picture 1.");
    } catch { this.flash("Gagal mengambil gambar. Coba unduh lalu unggah manual."); }
  },

  // tampilan
  out(j) { return (j.outputs || [])[0]; },
  isVideo(j) { return (this.out(j)?.mime || "").startsWith("video"); },
  isLive(j) { return LIVE.includes(j.status); },
  kindLabel(t) { return { video: "Video", image_edit: "Edit", image: "Gambar" }[t] || t; },
  cell(j, n) {
    const lit = Math.floor((j.progress || 0) / 5);
    return n <= lit ? "lit" : (n === lit + 1 && j.status === "running" ? "edge" : "");
  },
  stageText(j) {
    if (j.status === "queued" && j.queue_position != null) return `Antrean ke-${j.queue_position + 1}`;
    return j.stage || "Menyiapkan";
  },
  etaText(j) { return j.status === "running" && j.eta_s != null ? `±${j.eta_s} detik lagi` : ""; },
  elapsed(j) { this.tick; const t0 = j._t0 || (j.created_at ? j.created_at * 1000 : Date.now()); return Math.max(0, Math.round((Date.now() - t0) / 1000)); },
  summary() {
    const live = this.jobs.filter(j => this.isLive(j)).length;
    return live ? `${live} sedang diproses` : this.jobs.length ? `${this.jobs.length} pekerjaan` : "";
  },

  openSettings() { this.cfgDraft = { ...this.cfg }; this.$nextTick(() => this.$refs.dlg?.showModal()); },
  saveSettings() {
    this.cfg = { url: this.cfgDraft.url.trim().replace(/\/+$/, ""), key: this.cfgDraft.key.trim() };
    LS.set("h3.url", this.cfg.url); LS.set("h3.key", this.cfg.key);
    this.$refs.dlg.close(); this.connect();
  },
  flash(msg) { this.toast = msg; clearTimeout(this._tt); this._tt = setTimeout(() => (this.toast = ""), 3500); },
});
