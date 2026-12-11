"""Application settings, read from environment variables or a .env file."""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", env_ignore_empty=True)

    database_url: str = "sqlite:///./data/gst_inbox.db"
    upload_dir: Path = Path("./data/uploads")
    max_upload_mb: int = 15
    max_pdf_pages: int = 30
    max_image_pixels: int = 60_000_000

    secret_key: str = ""  # signs login cookies; when empty one is generated and kept next to the data
    session_hours: int = 12
    cookie_secure: bool = False  # set true when the app is served over https

    extractor: str = "auto"  # auto, local or sarvam (see app/services/pipeline.py)
    sarvam_api_key: str = ""
    sarvam_mode: str = "basic"  # basic (about Rs 1 per page) or advanced (Rs 2.50)

    ocr_engine: str = "auto"  # auto, ocria-nano or tesseract
    tesseract_cmd: str = ""
    liteparse_model_dir: str = ""

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    return Settings()
