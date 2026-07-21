import pytest
from pydantic import ValidationError

from app.config import Settings


def settings_data() -> dict[str, object]:
    return {
        "DATABASE_URL": "postgresql+asyncpg://user:pass@db/app",
        "ROOT_ADMIN_SECRET": "a" * 40,
        "SESSION_SECRET": "b" * 40,
        "INVITATION_SIGNING_SECRET": "c" * 40,
    }


def test_rejects_non_async_postgres_url() -> None:
    data = settings_data()
    data["DATABASE_URL"] = "sqlite+aiosqlite:///test.db"
    with pytest.raises(ValidationError):
        Settings(**data)


def test_production_requires_https_and_secure_cookie() -> None:
    data = settings_data() | {"APP_ENV": "production"}
    with pytest.raises(ValidationError):
        Settings(**data)


def test_valid_production_settings() -> None:
    data = settings_data() | {
        "APP_ENV": "production",
        "APP_BASE_URL": "https://bitp.example",
        "SESSION_COOKIE_SECURE": True,
    }
    assert Settings(**data).APP_ENV == "production"
