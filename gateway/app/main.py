"""
H3 Gateway — satu API publik di depan dua worker GPU:
  • Video  : FastVideo `fastvideo serve` (FastH3 OmniRef, turunan MiniMax-H3)  → text/ref → video+audio
  • Image  : SGLang / vLLM-Omni dengan MiniMaxAI/MiniMax-H3-Image              → image edit & text-to-image

Endpoint publik (semua butuh header  Authorization: Bearer <GATEWAY_API_KEY>):
  POST /v1/video/generations            buat job video (async)  → {id, status}
  GET  /v1/video/generations/{id}       status job
  GET  /v1/video/generations/{id}/content   unduh MP4
  GET  /v1/video/generations            daftar job milik key ini
  POST /v1/images/edits                 edit gambar (multipart, 1-16 gambar)
  POST /v1/images/generations           text-to-image
  GET  /v1/files/{name}                 unduh file hasil
  GET  /health                          status gateway + worker (tanpa auth)
"""
import asyncio
import base64
import hashlib
import logging
import mimetypes
import shutil
import time
import uuid
from pathlib import Path
from typing import Literal

import httpx
from fastapi import (BackgroundTasks, Depends, FastAPI, File, Form, Header, HTTPException, Request, UploadFile)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from .config import settings
from .jobs import JobStore

log = logging.getLogger("h3gw")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

app = FastAPI(title="H3 Gateway (FastVideo + MiniMax H3)", version="1.0.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

store = JobStore(settings.output_dir)
video_sem = asyncio.Semaphore(settings.max_concurrent_video)
image_sem = asyncio.Semaphore(settings.max_concurrent_image)

# H3: 24 fps, durasi 5/10/15 detik untuk OmniRef (124/243/362 frame)
SECONDS_TO_FRAMES = {5: 124, 10: 243, 15: 362}
SIZES = {
    "480p": {"16:9": "848x480", "9:16": "480x848", "1:1": "480x480", "4:3": "640x480", "3:4": "480x640", "21:9": "1120x480"},
    "768p": {"16:9": "1360x768", "9:16": "768x1360", "1:1": "768x768", "4:3": "1024x768", "3:4": "768x1024", "21:9": "1792x768"},
}


# ------------------------------------------------------------------ auth
def require_key(authorization: str = Header(default="")) -> str:
    if not settings.api_keys:
        raise HTTPException(500, "GATEWAY_API_KEYS belum diset di .env")
    key = authorization.removeprefix("Bearer ").strip()
    if key not in settings.api_keys:
        raise HTTPException(401, "API key salah atau tidak ada")
    return hashlib.sha256(key.encode()).hexdigest()[:16]  # owner id (tanpa menyimpan key)


def file_url(request: Request, name: str) -> str:
    base = settings.public_base_url.rstrip("/") or str(request.base_url).rstrip("/")
    return f"{base}/v1/files/{name}"


async def read_upload(f: UploadFile) -> tuple[bytes, str]:
    data = await f.read()
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(413, f"{f.filename} melebihi {settings.max_upload_mb}MB")
    return data, (f.content_type or mimetypes.guess_type(f.filename or "")[0] or "application/octet-stream")


def to_data_url(data: bytes, mime: str) -> str:
    return f"data:{mime};base64,{base64.b64encode(data).decode()}"


# ------------------------------------------------------------------ health
@app.get("/health")
async def health():
    out = {"gateway": "ok", "time": int(time.time())}
    async with httpx.AsyncClient(timeout=3) as c:
        for name, base in (("video_worker", settings.video_base), ("image_worker", settings.image_base)):
            try:
                r = await c.get(f"{base}/health")
                out[name] = "ok" if r.status_code < 500 else f"http {r.status_code}"
            except Exception as e:  # worker belum siap / tidak dijalankan
                out[name] = f"down ({type(e).__name__})"
    return out


# ------------------------------------------------------------------ VIDEO
class VideoRequest(BaseModel):
    prompt: str = Field(..., min_length=1, max_length=8000)
    seconds: Literal[5, 10, 15] = 5
    resolution: Literal["480p", "768p"] = "480p"
    aspect_ratio: Literal["16:9", "9:16", "1:1", "4:3", "3:4", "21:9"] = "16:9"
    seed: int | None = None
    # Referensi (URL http(s) atau data URL base64). Urutan = <Picture 1>, <Picture 2>, …
    image_refs: list[str] = Field(default_factory=list, max_length=9)
    audio_refs: list[str] = Field(default_factory=list, max_length=3)
    video_refs: list[str] = Field(default_factory=list, max_length=3)
    extra: dict = Field(default_factory=dict, description="Field tambahan diteruskan apa adanya ke FastVideo")


def build_video_payload(req: VideoRequest) -> dict:
    """Mapping request gateway → body OpenAI-style untuk `fastvideo serve`.
    Jika versi FastVideo Anda memakai nama field lain, sesuaikan di fungsi ini saja."""
    size = SIZES[req.resolution][req.aspect_ratio]
    refs = ([{"type": "image", "url": u} for u in req.image_refs]
            + [{"type": "video", "url": u} for u in req.video_refs]
            + [{"type": "audio", "url": u} for u in req.audio_refs])
    body = {"prompt": req.prompt, "seconds": str(req.seconds), "size": size,
            "num_frames": SECONDS_TO_FRAMES[req.seconds], "fps": 24}
    if req.seed is not None:
        body["seed"] = req.seed
    if refs:
        body["references"] = refs
    body.update(req.extra)
    return body


async def _save_video_from_response(c: httpx.AsyncClient, base: str, path: str, data: dict, dest: Path) -> bool:
    """Coba ambil video dari berbagai bentuk respons. True jika file tersimpan."""
    items = data.get("data") or []
    if items:
        it = items[0]
        if it.get("b64_json"):
            dest.write_bytes(base64.b64decode(it["b64_json"])); return True
        url = it.get("url", "")
        if url.startswith("file://"):
            src = Path(url[7:])
            if src.exists():
                shutil.copyfile(src, dest)
            return dest.exists()
        if url.startswith("http"):
            r = await c.get(url); r.raise_for_status(); dest.write_bytes(r.content); return True
    if data.get("status") == "completed" and data.get("id"):
        r = await c.get(f"{base}{path}/{data['id']}/content")
        if r.status_code == 200 and r.content:
            dest.write_bytes(r.content); return True
    return False


async def run_video_job(jid: str, payload: dict):
    base, path = settings.video_base, settings.video_upstream_path
    dest = store.files / f"{jid}.mp4"
    async with video_sem:
        store.update(jid, status="running", started_at=int(time.time()))
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(settings.video_timeout_s, connect=10)) as c:
                r = await c.post(f"{base}{path}", json=payload)
                if r.status_code >= 400:
                    raise RuntimeError(f"worker {r.status_code}: {r.text[:500]}")
                data = r.json()
                deadline = time.time() + settings.video_timeout_s
                # Mode async upstream: poll sampai selesai
                while not await _save_video_from_response(c, base, path, data, dest):
                    st = data.get("status")
                    if st in ("failed", "error", "cancelled"):
                        raise RuntimeError(f"worker gagal: {data.get('error') or data}")
                    if not data.get("id") or time.time() > deadline:
                        raise RuntimeError(f"respons worker tidak dikenali / timeout: {str(data)[:300]}")
                    store.update(jid, progress=data.get("progress", 0), upstream_id=data["id"])
                    await asyncio.sleep(3)
                    pr = await c.get(f"{base}{path}/{data['id']}")
                    pr.raise_for_status(); data = pr.json()
            store.update(jid, status="completed", progress=100, output={"file": dest.name, "bytes": dest.stat().st_size})
            log.info("video %s selesai (%d bytes)", jid, dest.stat().st_size)
        except Exception as e:
            log.exception("video %s gagal", jid)
            store.update(jid, status="failed", error=str(e))


def public_job(job: dict, request: Request) -> dict:
    j = {k: v for k, v in job.items() if k not in ("owner", "request")}
    j["prompt"] = job["request"].get("prompt")
    if job["status"] == "completed" and job.get("output"):
        j["url"] = file_url(request, job["output"]["file"])
    return j


@app.post("/v1/video/generations", status_code=202)
async def create_video(req: VideoRequest, bg: BackgroundTasks, request: Request, owner: str = Depends(require_key)):
    payload = build_video_payload(req)
    job = store.create("video", {"prompt": req.prompt, "seconds": req.seconds, "size": payload["size"]}, owner)
    bg.add_task(run_video_job, job["id"], payload)
    return public_job(job, request)


@app.post("/v1/video/generations/upload", status_code=202)
async def create_video_multipart(
    bg: BackgroundTasks, request: Request, owner: str = Depends(require_key),
    prompt: str = Form(...), seconds: int = Form(5), resolution: str = Form("480p"),
    aspect_ratio: str = Form("16:9"), seed: int | None = Form(None),
    images: list[UploadFile] = File(default=[]), audios: list[UploadFile] = File(default=[]),
):
    """Versi multipart: upload file referensi langsung (gambar/audio)."""
    imgs = [to_data_url(*(await read_upload(f))) for f in images]
    auds = [to_data_url(*(await read_upload(f))) for f in audios]
    req = VideoRequest(prompt=prompt, seconds=seconds, resolution=resolution, aspect_ratio=aspect_ratio,
                       seed=seed, image_refs=imgs, audio_refs=auds)
    return await create_video(req, bg, request, owner)


@app.get("/v1/video/generations")
async def list_videos(request: Request, owner: str = Depends(require_key)):
    return {"data": [public_job(j, request) for j in store.list(owner)]}


@app.get("/v1/video/generations/{jid}")
async def get_video(jid: str, request: Request, owner: str = Depends(require_key)):
    job = store.get(jid)
    if not job or job["owner"] != owner:
        raise HTTPException(404, "job tidak ditemukan")
    return public_job(job, request)


@app.get("/v1/video/generations/{jid}/content")
async def get_video_content(jid: str, owner: str = Depends(require_key)):
    job = store.get(jid)
    if not job or job["owner"] != owner:
        raise HTTPException(404, "job tidak ditemukan")
    if job["status"] != "completed":
        raise HTTPException(409, f"job belum selesai (status: {job['status']})")
    return FileResponse(store.files / job["output"]["file"], media_type="video/mp4", filename=f"{jid}.mp4")


# ------------------------------------------------------------------ IMAGE
async def _finish_image(request: Request, data: dict, response_format: str) -> dict:
    if response_format == "url":
        for it in data.get("data", []):
            if it.get("b64_json"):
                name = f"img_{uuid.uuid4().hex[:20]}.png"
                (store.files / name).write_bytes(base64.b64decode(it.pop("b64_json")))
                it["url"] = file_url(request, name)
    return data


@app.post("/v1/images/edits")
async def image_edit(
    request: Request, owner: str = Depends(require_key),
    prompt: str = Form(..., description="Rujuk gambar dengan <Picture 1>, <Picture 2>, …"),
    image: list[UploadFile] = File(..., description="1–16 gambar referensi, urutan penting"),
    size: str = Form("1024x1024"), seed: int | None = Form(None),
    response_format: Literal["b64_json", "url"] = Form("url"),
):
    if not 1 <= len(image) <= 16:
        raise HTTPException(400, "Jumlah gambar harus 1–16")
    files = []
    for f in image:
        data, mime = await read_upload(f)
        files.append(("image", (f.filename or "image.png", data, mime)))
    form = {"prompt": prompt, "size": size, "generator_device": "cpu",
            "num_inference_steps": "6", "guidance_scale": "1"}  # H3-Image hanya menerima 6 & 1
    if seed is not None:
        form["seed"] = str(seed)
    async with image_sem:
        async with httpx.AsyncClient(timeout=settings.image_timeout_s) as c:
            try:
                r = await c.post(f"{settings.image_base}/v1/images/edits", data=form, files=files)
            except httpx.HTTPError as e:
                raise HTTPException(503, f"image worker tidak bisa dihubungi: {e}")
    if r.status_code >= 400:
        return JSONResponse(status_code=r.status_code, content={"error": r.text[:1000]})
    return await _finish_image(request, r.json(), response_format)


class ImageGenRequest(BaseModel):
    prompt: str = Field(..., min_length=1, max_length=8000)
    size: str = "1024x1024"
    seed: int | None = None
    n: int = Field(1, ge=1, le=4)
    response_format: Literal["b64_json", "url"] = "url"


@app.post("/v1/images/generations")
async def image_generate(req: ImageGenRequest, request: Request, owner: str = Depends(require_key)):
    body = {"prompt": req.prompt, "size": req.size, "n": req.n, "generator_device": "cpu",
            "response_format": "b64_json"}
    if req.seed is not None:
        body["seed"] = req.seed
    async with image_sem:
        async with httpx.AsyncClient(timeout=settings.image_timeout_s) as c:
            try:
                r = await c.post(f"{settings.image_base}/v1/images/generations", json=body)
            except httpx.HTTPError as e:
                raise HTTPException(503, f"image worker tidak bisa dihubungi: {e}")
    if r.status_code >= 400:
        return JSONResponse(status_code=r.status_code, content={"error": r.text[:1000]})
    return await _finish_image(request, r.json(), req.response_format)


# ------------------------------------------------------------------ files
@app.get("/v1/files/{name}")
async def get_file(name: str, _: str = Depends(require_key)):
    p = (store.files / name).resolve()
    if p.parent != store.files.resolve() or not p.exists():
        raise HTTPException(404, "file tidak ditemukan")
    return FileResponse(p)
