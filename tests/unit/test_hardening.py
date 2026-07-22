import json
import logging

from httpx import ASGITransport, AsyncClient

from app.hardening import FixedWindowLimiter, RedactingJsonFormatter, redact
from app.main import create_app


async def test_security_policy_allows_swagger_ui_resources() -> None:
    app = create_app()

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        docs_response = await client.get("/docs")
        regular_response = await client.get("/api/v1/health")

    assert docs_response.status_code == 200
    docs_policy = docs_response.headers["content-security-policy"]
    assert "img-src 'self' https://fastapi.tiangolo.com" in docs_policy
    assert "style-src 'self' https://cdn.jsdelivr.net" in docs_policy
    assert "'sha256-QOOQu4W1oxGqd2nbXbxiA1Di6OHQOLQD+o+G9oWL8YY='" in docs_policy
    assert "connect-src 'self' https://cdn.jsdelivr.net" in docs_policy
    assert "'unsafe-inline'" not in docs_policy

    assert regular_response.status_code == 200
    regular_policy = regular_response.headers["content-security-policy"]
    assert "img-src 'self'; style-src 'self';" in regular_policy
    assert "style-src 'self' https://cdn.jsdelivr.net" not in regular_policy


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
