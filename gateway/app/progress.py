"""Pelacak progres job dari event WebSocket ComfyUI (/ws?clientId=...).

ComfyUI mengirim ke client yang mengantrekan prompt:
  execution_start {prompt_id} · execution_cached {nodes,prompt_id} · executing {node,prompt_id}
  progress {value,max,node,prompt_id} · executed {node,prompt_id} · execution_success/error
Persentase dihitung berbobot per jenis node (sampling paling berat), monoton naik.
"""
import asyncio
import json
import logging
import time

log = logging.getLogger("h3gw.progress")

# bobot kira-kira proporsional waktu eksekusi di GPU
WEIGHTS = {
    "KSampler": 60, "KSamplerAdvanced": 60, "SamplerCustomAdvanced": 60, "SamplerCustom": 60,
    "TextGenerateV2": 50, "TextGenerate": 50,
    "VAEDecode": 8, "VAEDecodeTiled": 8, "VAEDecodeAudio": 3,
    "UNETLoader": 4, "LoraLoaderModelOnly": 1, "CLIPLoader": 3, "DualCLIPLoader": 3, "VAELoader": 1,
    "MiniMaxH3ImageConditioning": 3, "MiniMaxH3ImageToVideo": 4,
    "CreateVideo": 2, "SaveVideo": 2, "SaveImage": 1,
}
STAGES = {
    "UNETLoader": "Memuat model", "LoraLoaderModelOnly": "Memuat LoRA", "CLIPLoader": "Memuat text encoder", "VAELoader": "Memuat VAE",
    "TextGenerateV2": "Prompt expander", "TextGenerate": "Prompt expander",
    "MiniMaxH3ImageConditioning": "Encode prompt & gambar", "MiniMaxH3ImageToVideo": "Encode prompt",
    "KSampler": "Sampling", "SamplerCustomAdvanced": "Sampling", "VAEDecode": "Decode gambar/video",
    "VAEDecodeAudio": "Decode audio", "CreateVideo": "Menyusun video", "SaveVideo": "Menyimpan",
    "SaveImage": "Menyimpan", "LoadImage": "Membaca gambar",
}


class PromptProgress:
    def __init__(self, prompt: dict):
        self.types = {nid: n.get("class_type", "") for nid, n in prompt.items()}
        self.done: set[str] = set()
        self.current: str | None = None
        self.frac = 0.0
        self.value = self.max = 0
        self.started = False
        self.pct = 0
        self.t_start: float | None = None

    def w(self, nid: str) -> float:
        return WEIGHTS.get(self.types.get(nid, ""), 0.5)

    def percent(self) -> int:
        total = sum(self.w(n) for n in self.types) or 1
        got = sum(self.w(n) for n in self.done)
        if self.current and self.current not in self.done:
            got += self.w(self.current) * self.frac
        self.pct = max(self.pct, min(99, int(got * 100 / total)))
        return self.pct

    def stage(self) -> str:
        if not self.started:
            return "Menunggu antrean"
        t = self.types.get(self.current or "", "")
        s = STAGES.get(t, "Memproses")
        if self.max and t in ("KSampler", "SamplerCustomAdvanced", "KSamplerAdvanced", "SamplerCustom"):
            s += f" {self.value}/{self.max}"
        elif self.max and t.startswith("TextGenerate"):
            s += f" {int(100 * self.value / self.max)}%"
        return s

    def eta(self) -> int | None:
        if not self.t_start or self.pct < 5:
            return None
        el = time.time() - self.t_start
        return max(0, int(el * (100 - self.pct) / self.pct))


class ProgressTracker:
    def __init__(self, ws_url: str):
        self.ws_url = ws_url
        self.prompts: dict[str, PromptProgress] = {}
        self._task: asyncio.Task | None = None
        self.connected = False

    def track(self, pid: str, prompt: dict) -> PromptProgress:
        p = self.prompts.setdefault(pid, PromptProgress(prompt))
        return p

    def forget(self, pid: str):
        self.prompts.pop(pid, None)

    def start(self):
        if not self._task:
            self._task = asyncio.create_task(self._loop())

    async def _loop(self):
        import websockets
        while True:
            try:
                async with websockets.connect(self.ws_url, max_size=None, ping_interval=20) as ws:
                    self.connected = True
                    log.info("terhubung ke WebSocket ComfyUI")
                    async for msg in ws:
                        if isinstance(msg, bytes):
                            continue  # preview gambar
                        self._handle(json.loads(msg))
            except Exception as e:  # noqa: BLE001
                self.connected = False
                log.warning("WebSocket ComfyUI terputus (%s), coba lagi…", type(e).__name__)
                await asyncio.sleep(3)

    def _handle(self, m: dict):
        t, d = m.get("type"), m.get("data") or {}
        p = self.prompts.get(d.get("prompt_id", ""))
        if not p:
            return
        if t == "execution_start":
            p.started, p.t_start = True, time.time()
        elif t == "execution_cached":
            p.started = True
            p.t_start = p.t_start or time.time()
            p.done.update(str(n) for n in d.get("nodes", []))
        elif t == "executing":
            node = d.get("node")
            if p.current and p.current != node:
                p.done.add(p.current)
            p.current, p.frac, p.value, p.max = (str(node) if node else None), 0.0, 0, 0
            if node is None:  # selesai
                p.done.update(p.types)
        elif t == "progress":
            node = str(d.get("node") or p.current or "")
            if node:
                p.current = node
            p.value, p.max = int(d.get("value", 0)), int(d.get("max", 0) or 0)
            p.frac = p.value / p.max if p.max else 0.0
        elif t == "executed":
            p.done.add(str(d.get("node")))
        p.percent()
