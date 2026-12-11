"""
H3 Gateway v2 — API publik di depan ComfyUI (MiniMax H3 / FastH3 / H3-Image).

Semua pekerjaan berbentuk JOB async:
  POST /v1/video            teks → video + audio (FastH3 8-step)
  POST /v1/image/edit       1–9 gambar + instruksi → gambar (H3-Image edit)
  POST /v1/image/generate   teks → gambar (H3-Image)
  GET  /v1/jobs/{id}        status + URL hasil (URL bertanda tangan, bisa dipakai langsung di <img>/<video>)
  GET  /v1/jobs             daftar job milik API key ini
  DELETE /v1/jobs/{id}      batalkan
  GET  /v1/models           workflow & opsi yang tersedia
  GET  /health              siap/antrean (publik, tanpa detail server)
  GET  /v1/status           detail server, workflow, storage (butuh API key)
  GET  /files/{name}        unduh hasil (butuh ?exp=&sig= atau API key)
  GET  /app                 platform web bawaan (folder platform/)
Tambahkan ?wait=true pada POST untuk menunggu sampai selesai (maks. 300 dtk).
Opsional "webhook_url": gateway mem-POST JSON job saat selesai/gagal (header X-H3-Signature = HMAC-SHA256 body).
"""
import asyncio
import base64
import hashlib
import hmac
import json
import logging
import mimetypes
import os
import random
import time
from pathlib import Path
from typing import Literal

import httpx
from fastapi import BackgroundTasks, Depends, FastAPI, File, Form, Header, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, HttpUrl

from .comfy import ComfyError, comfy, workflows
from .config import settings
from .jobs import JobStore
from .storage import storage

log = logging.getLogger("h3gw")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

app = FastAPI(title="H3 Gateway", version="2.2.0",
              description="API MiniMax H3 (video+audio) & H3-Image (edit/generate) di atas ComfyUI.")
app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in settings.cors_origins.split(",")],
                   allow_methods=["*"], allow_headers=["*"], expose_headers=["*"])

store = JobStore(settings.output_dir)
FILES = store.files
VIDEO_MP = {"480p": 0.4, "720p": 0.92, "768p": 0.98}


# ---------------------------------------------------------------- auth & util
def require_key(authorization: str = Header(default=""), x_api_key: str = Header(default="")) -> str:
    if not settings.api_keys:
        raise HTTPException(500, "GATEWAY_API_KEYS belum diset")
    key = x_api_key or authorization.removeprefix("Bearer ").strip()
    if key not in settings.api_keys:
        raise HTTPException(401, "API key salah atau tidak ada")
    return hashlib.sha256(key.encode()).hexdigest()[:16]


def sign(name: str, exp: int) -> str:
    return hmac.new(settings.signing_secret, f"{name}:{exp}".encode(), hashlib.sha256).hexdigest()[:32]


def file_url(request: Request | None, name: str) -> str:
    exp = int(time.time()) + settings.signed_url_ttl_s
    base = settings.public_base_url.rstrip("/") or (str(request.base_url).rstrip("/") if request else "")
    return f"{base}/files/{name}?exp={exp}&sig={sign(name, exp)}"


def public_job(job: dict, request: Request | None) -> dict:
    j = {k: v for k, v in job.items() if k not in ("owner", "webhook_url")}
    outs = []
    for o in j.get("outputs") or []:
        url = storage.url(o) or file_url(request, o["file"])
        o = {k: v for k, v in o.items() if k != "public_url"}
        o["url"] = url
        outs.append(o)
    j["outputs"] = outs
    return j


async def resolve_aspect(ar: str | None) -> str | None:
    if not ar:
        return None
    opts = await comfy.choices("ResolutionSelector", "aspect_ratio")
    for o in opts:
        if o.split(" ")[0] == ar:
            return o
    raise HTTPException(400, f"aspect_ratio tidak didukung. Pilihan: {[o.split(' ')[0] for o in opts]}")


async def fetch_image(src: str) -> tuple[bytes, str]:
    if src.startswith("data:"):
        if "," not in src:
            raise HTTPException(400, "data URL tidak valid")
        head, b64 = src.split(",", 1)
        return base64.b64decode(b64), "image." + (head.split("/")[1].split(";")[0] if "/" in head else "png")
    if src.startswith(("http://", "https://")):
        async with httpx.AsyncClient(timeout=60, follow_redirects=True) as c:
            r = await c.get(src)
            r.raise_for_status()
            if len(r.content) > settings.max_upload_mb * 2**20:
                raise HTTPException(413, "gambar terlalu besar")
            return r.content, os.path.basename(src.split("?")[0]) or "image.png"
    raise HTTPException(400, "image_urls harus URL http(s) atau data URL base64")


# ---------------------------------------------------------------- job runner
async def run_job(jid: str, wf_name: str, params: dict, uploads: list[tuple[bytes, str]]):
    job = store.get(jid)
    try:
        names = [await comfy.upload(d, n) for d, n in uploads]
        prompt, out_node = workflows.build(wf_name, params, names)

        def progress(state, pos, pct, stage, eta):
            store.update(jid, status=state, queue_position=pos, progress=pct, stage=stage, eta_s=eta)

        store.update(jid, status="queued", started_at=int(time.time()), progress=0, stage="Menunggu antrean")
        t0 = time.time()
        files = await comfy.run(prompt, out_node, on_progress=progress, timeout=settings.job_timeout_s)
        outputs = []
        for i, f in enumerate(files):
            data = await comfy.download(f)
            ext = os.path.splitext(f["filename"])[1] or ".bin"
            name = f"{jid}_{i}{ext}"
            mime = mimetypes.guess_type(name)[0] or "application/octet-stream"
            meta = {"file": name, "mime": mime, "bytes": len(data), "storage": "local"}
            if storage.r2_enabled:
                store.update(jid, stage="Mengunggah ke penyimpanan")
                meta.update(await storage.put(name, data, mime))
            if not storage.r2_enabled or settings.keep_local_copy:
                (FILES / name).write_bytes(data)
            outputs.append(meta)
        store.update(jid, status="completed", outputs=outputs, duration_s=round(time.time() - t0, 2),
                     progress=100, stage="Selesai", eta_s=0)
        log.info("job %s selesai %.1fs", jid, time.time() - t0)
    except Exception as e:  # noqa: BLE001
        log.exception("job %s gagal", jid)
        store.update(jid, status="failed", error=str(e), stage="Gagal")
    await send_webhook(jid)


async def send_webhook(jid: str):
    job = store.get(jid)
    url = job.get("webhook_url")
    if not url:
        return
    body = json.dumps(public_job(dict(job), None)).encode()
    sig = hmac.new(settings.signing_secret, body, hashlib.sha256).hexdigest()
    for attempt in range(3):
        try:
            async with httpx.AsyncClient(timeout=15) as c:
                r = await c.post(url, content=body, headers={"Content-Type": "application/json", "X-H3-Signature": sig})
            if r.status_code < 400:
                return
        except Exception:  # noqa: BLE001
            pass
        await asyncio.sleep(2 * (attempt + 1))


async def submit(bg: BackgroundTasks, request: Request, owner: str, kind: str, wf: str, params: dict,
                 uploads: list, public_params: dict, webhook_url: str | None, wait: bool):
    if wf not in workflows.names():
        raise HTTPException(503, f"workflow '{wf}' belum terpasang di server")
    job = store.create(kind, public_params, owner)
    store.update(job["id"], webhook_url=webhook_url, outputs=[])
    if wait:
        await run_job(job["id"], wf, params, uploads)
        return public_job(store.get(job["id"]), request)
    bg.add_task(run_job, job["id"], wf, params, uploads)
    return JSONResponse(public_job(store.get(job["id"]), request), status_code=202)


def seed_or_random(seed):
    return seed if seed is not None else random.randint(0, 2**50)


# ---------------------------------------------------------------- endpoints
@app.on_event("startup")
async def _startup():
    comfy.tracker.start()


@app.get("/health")
async def health():
    """Publik: hanya status siap & antrean (tanpa detail perangkat keras)."""
    try:
        h = await comfy.health()
        return {"status": "ok", "ready": True, "queue": h["queue_running"] + h["queue_pending"]}
    except Exception:  # noqa: BLE001
        return JSONResponse({"status": "starting", "ready": False, "queue": None}, status_code=503)


@app.get("/v1/status")
async def status(_: str = Depends(require_key)):
    """Detail server untuk admin (butuh API key)."""
    out = {"gateway": "ok", "version": app.version, "workflows": workflows.names(),
           "progress_stream": comfy.tracker.connected, "storage": await asyncio.to_thread(storage.check)}
    try:
        out.update(await comfy.health())
    except Exception as e:  # noqa: BLE001
        out["comfyui"] = f"down ({type(e).__name__})"
    return out


@app.get("/v1/models")
async def models(_: str = Depends(require_key)):
    try:
        ars = [o.split(" ")[0] for o in await comfy.choices("ResolutionSelector", "aspect_ratio")]
    except Exception:  # noqa: BLE001
        ars = []
    video_models = [m for m, (wf, _) in VIDEO_MODELS.items() if wf in workflows.names()]
    return {"workflows": workflows.names(), "video_models": video_models,
            "default_video_model": settings.default_video_model, "aspect_ratios": ars,
            "video_resolutions": list(VIDEO_MP), "video_seconds": {"min": 2, "max": 15}, "image_edit_max_images": 9}


# model video -> (workflow, file UNET yang harus ada di ComfyUI)
VIDEO_MODELS = {
    "fasth3": ("fasth3_t2v", None),
    "fasth3_nsfw": ("fasth3_modif", None),                                   # FastH3 8-step (default, tercepat)
    "sulphur3": ("sulphur3_t2v", "sulphur3/s3.safetensors"),          # Sulphur-3, 20 langkah
    "sulphur3_turbo": ("sulphur3_turbo_t2v", "sulphur3/s3.safetensors"),  # Sulphur-3 + Lightning LoRA, 6 langkah
}


async def unet_available(unet: str) -> bool:
    try:
        if unet in await comfy.choices("UNETLoader", "unet_name"):
            return True
        return unet in await comfy.choices("UNETLoader", "unet_name", refresh=True)  # mungkin baru diunduh
    except Exception:  # noqa: BLE001
        return True  # ComfyUI belum siap: biarkan job yang melaporkan error


class VideoReq(BaseModel):
    prompt: str = Field(..., min_length=1, max_length=12000)
    seconds: float = Field(5, ge=2, le=15)
    aspect_ratio: str = "16:9"
    resolution: Literal["480p", "720p", "768p"] = "480p"
    model: Literal["fasth3", "sulphur3", "sulphur3_turbo"] | None = None  # kosong = DEFAULT_VIDEO_MODEL
    seed: int | None = None
    webhook_url: HttpUrl | None = None


@app.post("/v1/video", status_code=202)
async def create_video(req: VideoReq, bg: BackgroundTasks, request: Request, wait: bool = False,
                       owner: str = Depends(require_key)):
    explicit = req.model is not None
    model = req.model or (settings.default_video_model if settings.default_video_model in VIDEO_MODELS else "fasth3")
    wf, unet = VIDEO_MODELS[model]
    if unet and not await unet_available(unet):
        if explicit:
            raise HTTPException(503, f"model '{model}' belum diunduh di server ({unet})")
        model = "fasth3"  # default belum terunduh di server ini: tetap layani dengan FastH3
        wf, unet = VIDEO_MODELS[model]
    req.model = model
    seed = seed_or_random(req.seed)
    params = {"prompt": req.prompt, "seconds": float(req.seconds), "seed": seed,
              "aspect_ratio": await resolve_aspect(req.aspect_ratio), "megapixels": VIDEO_MP[req.resolution]}
    pub = req.model_dump(exclude={"webhook_url"}) | {"seed": seed}
    return await submit(bg, request, owner, "video", wf, params, [], pub,
                        str(req.webhook_url) if req.webhook_url else None, wait)


class ImageReq(BaseModel):
    prompt: str = Field(..., min_length=1, max_length=12000)
    aspect_ratio: str = "1:1"
    megapixels: float = Field(4.0, ge=0.25, le=16)
    seed: int | None = None
    prompt_expansion: bool | None = None
    webhook_url: HttpUrl | None = None


@app.post("/v1/image/generate", status_code=202)
async def create_image(req: ImageReq, bg: BackgroundTasks, request: Request, wait: bool = False,
                       owner: str = Depends(require_key)):
    seed = seed_or_random(req.seed)
    pe = settings.default_prompt_expansion if req.prompt_expansion is None else req.prompt_expansion
    params = {"prompt": req.prompt, "seed": seed, "aspect_ratio": await resolve_aspect(req.aspect_ratio),
              "megapixels": req.megapixels, "prompt_expansion": pe}
    pub = req.model_dump(exclude={"webhook_url"}) | {"seed": seed, "prompt_expansion": pe}
    return await submit(bg, request, owner, "image", "h3_image_t2i", params, [], pub,
                        str(req.webhook_url) if req.webhook_url else None, wait)


@app.post("/v1/image/edit", status_code=202)
async def edit_image(
    bg: BackgroundTasks, request: Request, wait: bool = False, owner: str = Depends(require_key),
    prompt: str = Form(..., description="Rujuk gambar dengan <Picture 1>, <Picture 2>, …"),
    images: list[UploadFile] = File(default=[], description="1–9 file gambar (urutan = <Picture N>)"),
    image_urls: str = Form("", description="Alternatif: URL/data-URL gambar, JSON array atau satu per baris"),
    megapixels: float = Form(4.0), seed: int | None = Form(None),
    prompt_expansion: bool | None = Form(None), webhook_url: str | None = Form(None),
):
    uploads = []
    for f in images:
        data = await f.read()
        if len(data) > settings.max_upload_mb * 2**20:
            raise HTTPException(413, f"{f.filename} > {settings.max_upload_mb}MB")
        uploads.append((data, f.filename or "image.png"))
    if image_urls.strip():
        srcs = json.loads(image_urls) if image_urls.strip().startswith("[") else image_urls.split()
        uploads += [await fetch_image(s) for s in srcs]
    if not 1 <= len(uploads) <= 9:
        raise HTTPException(400, "kirim 1–9 gambar (images atau image_urls)")
    if not 0.25 <= megapixels <= 16:
        raise HTTPException(400, "megapixels 0.25–16")
    seed = seed_or_random(seed)
    pe = settings.default_prompt_expansion if prompt_expansion is None else prompt_expansion
    params = {"prompt": prompt, "seed": seed, "megapixels": megapixels, "prompt_expansion": pe}
    pub = {"prompt": prompt, "images": len(uploads), "megapixels": megapixels, "seed": seed, "prompt_expansion": pe}
    return await submit(bg, request, owner, "image_edit", "h3_image_edit", params, uploads, pub, webhook_url, wait)


@app.get("/v1/jobs")
async def list_jobs(request: Request, limit: int = Query(50, le=500), owner: str = Depends(require_key)):
    return {"data": [public_job(j, request) for j in store.list(owner, limit)]}


@app.get("/v1/jobs/{jid}")
async def get_job(jid: str, request: Request, owner: str = Depends(require_key)):
    job = store.get(jid)
    if not job or job["owner"] != owner:
        raise HTTPException(404, "job tidak ditemukan")
    return public_job(job, request)


@app.delete("/v1/jobs/{jid}")
async def cancel_job(jid: str, owner: str = Depends(require_key)):
    job = store.get(jid)
    if not job or job["owner"] != owner:
        raise HTTPException(404, "job tidak ditemukan")
    if job["status"] in ("completed", "failed", "cancelled"):
        return {"id": jid, "status": job["status"]}
    async with httpx.AsyncClient(timeout=10) as c:
        await c.post(f"{settings.comfy_url}/interrupt")
    store.update(jid, status="cancelled")
    return {"id": jid, "status": "cancelled"}


@app.get("/files/{name}")
async def get_file(name: str, exp: int = 0, sig: str = "", authorization: str = Header(default=""),
                   x_api_key: str = Header(default="")):
    ok_sig = exp > time.time() and hmac.compare_digest(sig, sign(name, exp))
    if not ok_sig:
        require_key(authorization, x_api_key)
    p = (FILES / name).resolve()
    if p.parent != FILES.resolve() or not p.exists():
        raise HTTPException(404, "file tidak ditemukan")
    return FileResponse(p, headers={"Cache-Control": "private, max-age=86400"})


# ---------------------------------------------------------------- platform web bawaan
_PLATFORM = Path(__file__).resolve().parents[2] / "platform"
if _PLATFORM.exists():
    app.mount("/app", StaticFiles(directory=_PLATFORM, html=True), name="app")

    @app.get("/", include_in_schema=False)
    async def root():
        return RedirectResponse("/app/")
