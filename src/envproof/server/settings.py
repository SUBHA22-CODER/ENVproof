from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Read from ``ENVPROOF_*`` variables. An empty variable counts as not set."""

    model_config = SettingsConfigDict(env_prefix="ENVPROOF_", extra="ignore", env_ignore_empty=True)

    database_url: str = "postgresql+psycopg://envproof:envproof@localhost:5432/envproof"
    redis_url: str = "redis://localhost:6379/0"
    public_url: str = "http://localhost:3000"
    docs: bool = False
    log_level: str = "INFO"

    github_app_id: str | None = None
    github_private_key: SecretStr | None = None
    github_private_key_file: Path | None = None
    github_webhook_secret: SecretStr | None = None
    github_api_url: str = "https://api.github.com"
    github_url: str = "https://github.com"

    requests_per_minute: int = Field(default=120, ge=1)
    clone_timeout: int = Field(default=180, ge=10)
    run_timeout: int = Field(default=3600, ge=60)
    sandbox_memory: str = "2g"
    sandbox_cpus: str = "2"
    allowed_images: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _read_key_file(self) -> Settings:
        if self.github_private_key is None and self.github_private_key_file:
            self.github_private_key = SecretStr(self.github_private_key_file.read_text("utf-8"))
        return self

    @property
    def github_ready(self) -> bool:
        return bool(self.github_app_id and self.github_private_key)


@lru_cache
def get_settings() -> Settings:
    return Settings()
