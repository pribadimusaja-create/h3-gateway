from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file="../.env", extra="ignore")

    gateway_api_keys: str = ""
    output_dir: str = "/workspace/outputs"
    public_base_url: str = ""  # mis. https://IP:PORT (opsional, untuk URL hasil absolut)

    video_worker_url: str = ""
    video_worker_port: int = 8100
    video_upstream_path: str = "/v1/videos"
    image_worker_url: str = ""
    image_worker_port: int = 8200

    max_concurrent_video: int = 1
    max_concurrent_image: int = 1
    video_timeout_s: int = 3600
    image_timeout_s: int = 900
    max_upload_mb: int = 50

    @property
    def api_keys(self) -> set[str]:
        return {k.strip() for k in self.gateway_api_keys.split(",") if k.strip()}

    @property
    def video_base(self) -> str:
        return self.video_worker_url or f"http://127.0.0.1:{self.video_worker_port}"

    @property
    def image_base(self) -> str:
        return self.image_worker_url or f"http://127.0.0.1:{self.image_worker_port}"


settings = Settings()
