"""All configuration, from environment variables. The only module that reads the environment."""

from __future__ import annotations

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    gemini_api_key: str = Field(default="", repr=False)
    extract_models: str = "gemini-3.5-flash-lite,gemini-3.6-flash"
    ocr_models: str = "gemini-3.6-flash,gemini-3.8-flash"
    extract_rpm: int = 15
    decisions_rpm: int = 150
    decisions_enabled: bool = True

    database_url: str = "sqlite:///./var/firstseen.db"
    model_cache_path: str = ""
    seed_demo: bool = True
    replay_only: bool = False
    cors_origins: str = "http://localhost:3000"
    log_level: str = "INFO"
    max_upload_mb: int = 15
    worker_concurrency: int = 2

    @property
    def extract_model_chain(self) -> tuple[str, ...]:
        return tuple(m.strip() for m in self.extract_models.split(",") if m.strip())

    @property
    def ocr_model_chain(self) -> tuple[str, ...]:
        return tuple(m.strip() for m in self.ocr_models.split(",") if m.strip())

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def live_models(self) -> bool:
        return bool(self.gemini_api_key) and not self.replay_only


@lru_cache
def get_settings() -> Settings:
    return Settings()
