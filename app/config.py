"""Application settings, read from environment variables or a .env file."""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", env_ignore_empty=True)

    database_url: str = "sqlite:///./data/gst_inbox.db"
    upload_dir: Path = Path("./data/uploads")
    max_upload_mb: int = 15

    extractor: str = "auto"  # auto, local, sarvam or claude (see app/services/pipeline.py)
    sarvam_api_key: str = ""
    sarvam_mode: str = "basic"  # basic (about Rs 1 per page) or advanced (Rs 2.50)

    anthropic_api_key: str = ""
    anthropic_model: str = "claude-opus-5-5"

    ocr_engine: str = "auto"  # auto, ocria-nano or tesseract
    tesseract_cmd: str = ""
    liteparse_model_dir: str = ""

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    return Settings()
