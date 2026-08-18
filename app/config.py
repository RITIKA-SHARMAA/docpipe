from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    database_url: str = "postgresql+psycopg://docpipe:docpipe@localhost:5432/docpipe"
    storage_dir: Path = Path("storage")
    ocr_dpi: int = 300
    ocr_language: str = "eng"
    max_upload_bytes: int = 50 * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    """Cached so the whole process shares one Settings instance.

    The cache is why the test suite sets its environment variables before it
    imports anything from `app`.
    """
    return Settings()
