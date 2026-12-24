"""Environment-backed application configuration."""

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    database_path: Path
    environment: str = "development"
    api_key: str | None = None

    @classmethod
    def from_env(cls) -> "Settings":
        raw_path = os.getenv("CROP_DATABASE_PATH", "data/crop.db")
        return cls(
            database_path=Path(raw_path).expanduser(),
            environment=os.getenv("CROP_ENV", "development").strip().lower(),
            api_key=os.getenv("CROP_API_KEY", "").strip() or None,
        )

    def validate(self) -> None:
        if self.environment not in {"development", "test", "production"}:
            raise ValueError("CROP_ENV must be development, test, or production.")
        if self.environment == "production" and not self.api_key:
            raise ValueError("CROP_API_KEY is required when CROP_ENV=production.")
        if self.api_key is not None and len(self.api_key.strip()) < 24:
            raise ValueError("CROP_API_KEY must contain at least 24 characters.")
