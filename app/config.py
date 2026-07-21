from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import AnyHttpUrl, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Validated application configuration loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=True,
    )

    APP_ENV: Literal["development", "test", "production"] = "development"
    APP_HOST: str = "0.0.0.0"
    APP_PORT: int = Field(default=8000, ge=1, le=65535)
    APP_BASE_URL: AnyHttpUrl = AnyHttpUrl("http://localhost:8000")

    DATABASE_URL: str
    ROOT_ADMIN_SECRET: SecretStr
    SESSION_SECRET: SecretStr
    INVITATION_SIGNING_SECRET: SecretStr

    LOCAL_STORAGE_PATH: Path = Path("./uploads")
    MAX_SCREENSHOT_SIZE_MB: int = Field(default=8, ge=1, le=50)
    MAX_REQUEST_SIZE_MB: int = Field(default=10, ge=1, le=64)
    SUBMISSION_RATE_LIMIT: int = Field(default=30, ge=1, le=1000)
    RATE_LIMIT_WINDOW_SECONDS: int = Field(default=60, ge=1, le=3600)
    SESSION_COOKIE_SECURE: bool = False
    SESSION_COOKIE_SAMESITE: Literal["lax", "strict"] = "lax"
    SESSION_TTL_HOURS: int = Field(default=12, ge=1, le=168)
    INVITATION_TTL_HOURS: int = Field(default=48, ge=1, le=720)
    BITP_DOWNLOAD_URL: AnyHttpUrl | None = None
    ROOT_LOGIN_ENABLED: bool = True

    @field_validator("DATABASE_URL")
    @classmethod
    def require_async_postgres(cls, value: str) -> str:
        if not value.startswith("postgresql+asyncpg://"):
            raise ValueError("DATABASE_URL must use postgresql+asyncpg")
        return value

    @model_validator(mode="after")
    def validate_production_security(self) -> Settings:
        secrets = (
            self.ROOT_ADMIN_SECRET,
            self.SESSION_SECRET,
            self.INVITATION_SIGNING_SECRET,
        )
        if self.APP_ENV == "production":
            weak_markers = ("replace-with", "changeme", "secret")
            for secret in secrets:
                raw = secret.get_secret_value()
                if len(raw) < 32 or any(marker in raw.lower() for marker in weak_markers):
                    raise ValueError("production secrets must be random and at least 32 characters")
            if not self.SESSION_COOKIE_SECURE:
                raise ValueError("SESSION_COOKIE_SECURE must be true in production")
            if self.APP_BASE_URL.scheme != "https":
                raise ValueError("APP_BASE_URL must use HTTPS in production")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
