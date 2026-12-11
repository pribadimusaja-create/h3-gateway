"""Klien ComfyUI + pengisi workflow API dari bindings.json."""
import asyncio
import copy
import json
import os
import re
import time
import uuid

import httpx

from .config import settings
from .progress import ProgressTracker


class ComfyError(RuntimeError):
    pass


class Workflows:
    """Memuat workflow API (versi 'resolved' bila ada) dan bindings parameternya."""

    def __init__(self, root: str):
        self.root = os.path.abspath(root)
        self.bindings = json.load(open(os.path.join(self.root, "bindings.json")))
        self._cache: dict[str, dict] = {}

    def names(self) -> list[str]:
        return [k for k in self.bindings if not k.startswith("_") and self._path(k)]

    def _path(self, name: str) -> str | None:
        for p in (os.path.join(self.root, "resolved", f"{name}.api.json"), os.path.join(self.root, f"{name}.api.json")):
            if os.path.exists(p):
                return p
        return None

    def load(self, name: str) -> dict:
        if name not in self._cache:
            p = self._path(name)
            if not p:
                raise ComfyError(f"workflow '{name}' tidak tersedia")
            wf = json.load(open(p))
            unresolved = [n for n, v in wf.items() for x in v["inputs"].values()
                          if isinstance(x, str) and x.startswith("@template:")]
            if unresolved:
                raise ComfyError(f"workflow '{name}' belum di-resolve (jalankan scripts/comfy/resolve_workflows.py)")
            self._cache[name] = wf
        return copy.deepcopy(self._cache[name])

    def build(self, name: str, params: dict, images: list[str] | None = None) -> tuple[dict, str]:
        """Isi parameter ke workflow. Kembalikan (prompt_api, output_node_id)."""
        b = self.bindings[name]
        wf = self.load(name)
        for key, value in params.items():
            if value is None:
                continue
            for node, inp in b["params"].get(key, []):
                wf[node]["inputs"][inp] = value
        images = images or []
        if images:
            for node, inp in b["params"].get("image_1", []):
                wf[node]["inputs"][inp] = images[0]
            extra = b.get("extra_images")
            if len(images) > 1:
                if not extra:
                    raise ComfyError(f"workflow '{name}' hanya menerima 1 gambar")
                if len(images) > extra["max"]:
                    raise ComfyError(f"maksimal {extra['max']} gambar")
                for i, img in enumerate(images[1:], start=2):
                    load_id = f"{extra['load']}_{i}"
                    wf[load_id] = copy.deepcopy(wf[extra["load"]])
                    wf[load_id]["inputs"]["image"] = img
                    prev = load_id
                    for step in extra["chain"]:
                        nid = f"{step}_{i}"
                        wf[nid] = copy.deepcopy(wf[step])
                        wf[nid]["inputs"]["input"] = [prev, 0]
                        prev = nid
                    for node, tmpl in extra["targets"]:
                        wf[node]["inputs"][tmpl.format(i=i)] = [prev, 0]
        return wf, b["output"]


class ComfyClient:
    def __init__(self, base: str):
        self.base = base.rstrip("/")
        self.client_id = uuid.uuid4().hex
        self._choices: dict[str, list[str]] = {}
        ws = re.sub(r"^http", "ws", self.base)
        self.tracker = ProgressTracker(f"{ws}/ws?clientId={self.client_id}")

    async def health(self) -> dict:
        async with httpx.AsyncClient(timeout=5) as c:
            s = (await c.get(f"{self.base}/system_stats")).json()
            q = (await c.get(f"{self.base}/queue")).json()
        dev = (s.get("devices") or [{}])[0]
        return {"comfyui": s.get("system", {}).get("comfyui_version"), "gpu": re.sub(r"^cuda:\d+\s*|\s*:\s*\w+$", "", dev.get("name") or "").replace("NVIDIA ", ""),
                "vram_free_gb": round(dev.get("vram_free", 0) / 2**30, 1),
                "queue_running": len(q.get("queue_running", [])), "queue_pending": len(q.get("queue_pending", []))}

    async def choices(self, node_class: str, inp: str, refresh: bool = False) -> list[str]:
        key = f"{node_class}.{inp}"
        if refresh or key not in self._choices:
            async with httpx.AsyncClient(timeout=10) as c:
                info = (await c.get(f"{self.base}/object_info/{node_class}")).json()[node_class]["input"]
            spec = {**info.get("required", {}), **info.get("optional", {})}.get(inp, [[]])
            opts = spec[0] if isinstance(spec[0], list) else spec[1].get("options", []) if len(spec) > 1 and isinstance(spec[1], dict) else []
            self._choices[key] = list(opts)
        return self._choices[key]

    async def upload(self, data: bytes, filename: str) -> str:
        safe = re.sub(r"[^A-Za-z0-9._-]", "_", filename or "image.png")
        name = f"gw_{uuid.uuid4().hex[:12]}_{safe}"
        async with httpx.AsyncClient(timeout=60) as c:
            r = await c.post(f"{self.base}/upload/image", files={"image": (name, data)},
                             data={"overwrite": "true", "type": "input"})
        if r.status_code >= 400:
            raise ComfyError(f"upload gagal: {r.text[:300]}")
        j = r.json()
        return f"{j['subfolder']}/{j['name']}" if j.get("subfolder") else j["name"]

    async def run(self, prompt: dict, output_node: str, on_progress=None, timeout: int = 1800) -> list[dict]:
        pid = str(uuid.uuid4())
        prog = self.tracker.track(pid, prompt)  # daftar sebelum submit agar event awal tidak hilang
        async with httpx.AsyncClient(timeout=30) as c:
            r = await c.post(f"{self.base}/prompt", json={"prompt": prompt, "client_id": self.client_id, "prompt_id": pid})
            if r.status_code >= 400:
                self.tracker.forget(pid)
                raise ComfyError(f"ComfyUI menolak workflow: {r.text[:800]}")
            real = r.json().get("prompt_id", pid)
            if real != pid:  # ComfyUI lama yang mengabaikan prompt_id klien
                self.tracker.prompts[real] = self.tracker.prompts.pop(pid)
                pid = real
            t0 = time.time()
            try:
                return await self._wait(c, pid, prog, output_node, on_progress, timeout, t0)
            finally:
                self.tracker.forget(pid)

    async def _wait(self, c, pid, prog, output_node, on_progress, timeout, t0):
            while True:
                await asyncio.sleep(1.0)
                h = (await c.get(f"{self.base}/history/{pid}")).json()
                if pid in h:
                    entry = h[pid]
                    st = entry.get("status", {})
                    if st.get("status_str") == "error":
                        msgs = [m for m in st.get("messages", []) if m[0] == "execution_error"]
                        detail = msgs[-1][1].get("exception_message", "") if msgs else st
                        raise ComfyError(f"eksekusi gagal: {str(detail)[:800]}")
                    if st.get("completed") or st.get("status_str") == "success":
                        out = entry.get("outputs", {}).get(output_node) or {}
                        files = [f for v in out.values() if isinstance(v, list) for f in v
                                 if isinstance(f, dict) and f.get("filename")]
                        if not files:
                            raise ComfyError("workflow selesai tetapi tidak ada file output")
                        return files
                elif on_progress:
                    q = (await c.get(f"{self.base}/queue")).json()
                    running = prog.started or any(x[1] == pid for x in q.get("queue_running", []))
                    pos = next((i for i, x in enumerate(q.get("queue_pending", [])) if x[1] == pid), None)
                    on_progress("running" if running else "queued", pos, prog.percent(),
                                prog.stage() if running else "Menunggu antrean", prog.eta())
                if time.time() - t0 > timeout:
                    await c.post(f"{self.base}/interrupt")
                    raise ComfyError("timeout")

    async def download(self, f: dict) -> bytes:
        async with httpx.AsyncClient(timeout=300) as c:
            r = await c.get(f"{self.base}/view", params={"filename": f["filename"], "subfolder": f.get("subfolder", ""),
                                                         "type": f.get("type", "output")})
            r.raise_for_status()
            return r.content


workflows = Workflows(settings.workflows_dir)
comfy = ComfyClient(settings.comfy_url)
