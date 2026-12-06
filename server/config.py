"""Configuration loaded from environment variables / .env file."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from pydantic_settings import BaseSettings

ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    # Storage: the PDFs themselves, and the note-recognition results.
    sheetrunner_library: str = str(ROOT / "library")
    sheetrunner_analysis: str = str(ROOT / "analysis")
    # Composer, arranger, title and stars, keyed by filename.
    sheetrunner_metadata: str = str(ROOT / "metadata.json")

    # Audiveris launcher (e.g. /opt/audiveris/bin/Audiveris).
    # Unset = note recognition is disabled and the UI says so.
    audiveris_cmd: Optional[str] = None
    # Per page. Audiveris typically takes 15–30 s per page.
    audiveris_timeout_seconds: int = 900
    # Pieces read in parallel. One Audiveris run uses about two cores.
    analysis_workers: int = 2

    max_upload_mb: int = 60

    # Server
    host: str = "127.0.0.1"
    port: int = 5187

    # CORS (comma-separated list)
    cors_allowed_origins: str = "http://localhost:5176,http://127.0.0.1:5176"

    # Enables /docs, /redoc and /openapi.json.
    debug: bool = False

    class Config:
        env_file = str(ROOT / ".env")
        env_file_encoding = "utf-8"
        extra = "ignore"

    @property
    def library_dir(self) -> Path:
        return Path(self.sheetrunner_library).expanduser()

    @property
    def analysis_dir(self) -> Path:
        return Path(self.sheetrunner_analysis).expanduser()

    @property
    def metadata_path(self) -> Path:
        return Path(self.sheetrunner_metadata).expanduser()

    @property
    def audiveris(self) -> Optional[str]:
        return str(Path(self.audiveris_cmd).expanduser()) if self.audiveris_cmd else None

    @property
    def cors_origins(self) -> list[str]:
        return [o.strip() for o in self.cors_allowed_origins.split(",") if o.strip()]


settings = Settings()
