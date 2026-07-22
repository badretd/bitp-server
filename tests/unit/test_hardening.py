import json
import logging

from httpx import ASGITransport, AsyncClient

from app.hardening import FixedWindowLimiter, RedactingJsonFormatter, redact
from app.main import create_app


async def test_security_policy_allows_swagger_ui_stylesheet() -> None:
    app = create_app()

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.get("/docs")

    assert response.status_code == 200
    assert "style-src 'self' https://cdn.jsdelivr.net" in response.headers[
        "content-security-policy"
    ]


def test_redaction_handles_nested_structures() -> None:
    value = {
        "email": "traveler@example.test",
        "password": "do-not-log",
        "nested": [{"invitation_token": "also-secret", "role": "viewer"}],
    }
    assert redact(value) == {
        "email": "traveler@example.test",
        "password": "[REDACTED]",
        "nested": [{"invitation_token": "[REDACTED]", "role": "viewer"}],
    }


def test_json_formatter_redacts_message_and_structured_fields() -> None:
    record = logging.LogRecord(
        "bitp.test",
        logging.INFO,
        __file__,
        1,
        "authentication token=raw-token",
        (),
        None,
    )
    record.fields = {"session_id": "raw-session", "status": "failed"}
    payload = json.loads(RedactingJsonFormatter().format(record))
    assert "raw-token" not in payload["message"]
    assert payload["fields"] == {"session_id": "[REDACTED]", "status": "failed"}


def test_fixed_window_limiter_recovers_after_window() -> None:
    limiter = FixedWindowLimiter(limit=2, window_seconds=10)
    assert limiter.allow("peer", now=0)
    assert limiter.allow("peer", now=1)
    assert not limiter.allow("peer", now=2)
    assert limiter.allow("peer", now=11)
