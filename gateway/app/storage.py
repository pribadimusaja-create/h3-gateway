"""Penyimpanan hasil: lokal (default) atau Cloudflare R2 (S3-compatible).

R2 aktif bila R2_ACCOUNT_ID, R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY dan R2_BUCKET diisi.
- R2_PUBLIC_BASE_URL diisi (custom domain / r2.dev bucket publik) → URL permanen https://cdn.domain/…/file.mp4
- kosong → URL presigned (berlaku R2_PRESIGN_TTL detik, dibuat ulang setiap job dibaca)
"""
import asyncio
import logging
from functools import cached_property

from .config import settings

log = logging.getLogger("h3gw.storage")


class Storage:
    @property
    def r2_enabled(self) -> bool:
        s = settings
        return bool(s.r2_account_id and s.r2_access_key_id and s.r2_secret_access_key and s.r2_bucket)

    @cached_property
    def _s3(self):
        import boto3
        from botocore.config import Config
        endpoint = settings.r2_endpoint or f"https://{settings.r2_account_id}.r2.cloudflarestorage.com"
        return boto3.client("s3", endpoint_url=endpoint, region_name="auto",
                            aws_access_key_id=settings.r2_access_key_id,
                            aws_secret_access_key=settings.r2_secret_access_key,
                            config=Config(signature_version="s3v4", retries={"max_attempts": 4, "mode": "standard"}))

    def key(self, name: str) -> str:
        prefix = settings.r2_prefix.strip("/")
        return f"{prefix}/{name}" if prefix else name

    async def put(self, name: str, data: bytes, mime: str) -> dict:
        """Unggah ke R2. Kembalikan metadata yang disimpan di job."""
        k = self.key(name)
        await asyncio.to_thread(self._s3.put_object, Bucket=settings.r2_bucket, Key=k, Body=data, ContentType=mime,
                                CacheControl="public, max-age=31536000, immutable")
        meta = {"storage": "r2", "r2_key": k}
        if settings.r2_public_base_url:
            meta["public_url"] = f"{settings.r2_public_base_url.rstrip('/')}/{k}"
        return meta

    def url(self, output: dict) -> str | None:
        if output.get("public_url"):
            return output["public_url"]
        if output.get("r2_key") and self.r2_enabled:
            return self._s3.generate_presigned_url("get_object", Params={"Bucket": settings.r2_bucket, "Key": output["r2_key"]},
                                                   ExpiresIn=settings.r2_presign_ttl_s)
        return None

    def check(self) -> str:
        if not self.r2_enabled:
            return "local"
        try:
            self._s3.head_bucket(Bucket=settings.r2_bucket)
            return "r2"
        except Exception as e:  # noqa: BLE001
            return f"r2-error ({type(e).__name__})"


storage = Storage()
