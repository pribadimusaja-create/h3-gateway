import os
import secrets

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file="../.env", extra="ignore")

    # --- akses ---
    gateway_api_keys: str = ""             # dipisah koma
    cors_origins: str = "*"                # mis. https://web-anda.com,https://admin.web-anda.com
    public_base_url: str = ""              # URL publik gateway (mis. https://api.domain.com); kosong = dari request
    url_signing_secret: str = ""           # untuk URL hasil bertanda tangan; kosong = acak per start
    signed_url_ttl_s: int = 24 * 3600

    # --- ComfyUI ---
    comfy_url: str = "http://127.0.0.1:8188"
    workflows_dir: str = os.path.join(os.path.dirname(__file__), "..", "workflows")
    default_prompt_expansion: bool = True  # prompt expander H3-Image (lebih bagus, +10-20 dtk)
    default_video_model: str = "sulphur3_turbo"  # model /v1/video bila request tidak menyebut "model"
    job_timeout_s: int = 1800

    # --- Cloudflare R2 (opsional) ---
    r2_account_id: str = ""
    r2_access_key_id: str = ""
    r2_secret_access_key: str = ""
    r2_bucket: str = ""
    r2_public_base_url: str = ""          # mis. https://cdn.domain-anda.com (custom domain bucket); kosong = presigned
    r2_prefix: str = "h3"
    r2_presign_ttl_s: int = 7 * 24 * 3600
    r2_endpoint: str = ""                  # override (jurisdiction EU: https://<acc>.eu.r2.cloudflarestorage.com)
    keep_local_copy: bool = False          # simpan juga di disk server bila R2 aktif

    # --- penyimpanan ---
    output_dir: str = "/workspace/outputs"
    max_upload_mb: int = 30
    max_job_history: int = 2000

    @property
    def api_keys(self) -> set[str]:
        return {k.strip() for k in self.gateway_api_keys.split(",") if k.strip()}

    @property
    def signing_secret(self) -> bytes:
        return (self.url_signing_secret or _RUNTIME_SECRET).encode()


_RUNTIME_SECRET = secrets.token_hex(32)
settings = Settings()
