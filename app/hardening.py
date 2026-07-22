from __future__ import annotations

import json
import logging
import re
import time
from collections import defaultdict, deque

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.config import Settings

logger = logging.getLogger("bitp.security")
_SENSITIVE_KEY = re.compile(r"password|secret|token|authorization|cookie|session", re.IGNORECASE)
_SENSITIVE_TEXT = re.compile(
    r"(?i)(password|secret|token|authorization|cookie|session)(\s*[:=]\s*)([^\s&,;]+)"
)
_REDACTED = "[REDACTED]"


def redact(value: object) -> object:
    """Recursively remove credential-like values before structured logging."""
    if isinstance(value, dict):
        return {
            str(key): _REDACTED if _SENSITIVE_KEY.search(str(key)) else redact(item)
            for key, item in value.items()
        }
    if isinstance(value, list | tuple):
        return [redact(item) for item in value]
    return value


class RedactingJsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        message = _SENSITIVE_TEXT.sub(rf"\1\2{_REDACTED}", record.getMessage())
        payload: dict[str, object] = {
            "timestamp": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "message": message,
        }
        fields = getattr(record, "fields", None)
        if isinstance(fields, dict):
            payload["fields"] = redact(fields)
        if record.exc_info and record.exc_info[0] is not None:
            payload["exception"] = record.exc_info[0].__name__
        return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def configure_logging() -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(RedactingJsonFormatter())
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    logging.getLogger("httpx").setLevel(logging.WARNING)


def _json_error(code: str, message: str) -> bytes:
    return json.dumps(
        {"error": {"code": code, "message": message, "details": {}}},
        separators=(",", ":"),
    ).encode()


async def _send_json(send: Send, status: int, code: str, message: str) -> None:
    body = _json_error(code, message)
    await send(
        {
            "type": "http.response.start",
            "status": status,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode()),
                (b"cache-control", b"no-store"),
                (b"retry-after", b"60")
                if status == 429
                else (b"x-content-type-options", b"nosniff"),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})


class FixedWindowLimiter:
    """Small process-local limiter; deployments must keep proxy-level limits as a second layer."""

    def __init__(self, limit: int, window_seconds: int) -> None:
        self.limit = limit
        self.window_seconds = window_seconds
        self._attempts: dict[str, deque[float]] = defaultdict(deque)

    def allow(self, key: str, now: float | None = None) -> bool:
        current = time.monotonic() if now is None else now
        cutoff = current - self.window_seconds
        attempts = self._attempts[key]
        while attempts and attempts[0] <= cutoff:
            attempts.popleft()
        if len(attempts) >= self.limit:
            return False
        attempts.append(current)
        return True


class RequestHardeningMiddleware:
    def __init__(self, app: ASGIApp, settings: Settings) -> None:
        self.app = app
        self.settings = settings
        self.submission_limiter = FixedWindowLimiter(
            settings.SUBMISSION_RATE_LIMIT, settings.RATE_LIMIT_WINDOW_SECONDS
        )

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path = scope.get("path", "")
        method = scope.get("method", "GET")
        headers = {key.lower(): value for key, value in scope.get("headers", [])}
        if method == "POST" and path == "/api/v1/submissions":
            client = scope.get("client")
            peer = client[0] if client else "unknown"
            if not self.submission_limiter.allow(peer):
                logger.warning("submission rate limited", extra={"fields": {"peer": peer}})
                await _send_json(send, 429, "RATE_LIMITED", "Too many submission attempts")
                return
            maximum = self.settings.MAX_REQUEST_SIZE_MB * 1024 * 1024
            declared = headers.get(b"content-length")
            if declared is not None:
                try:
                    declared_size = int(declared)
                    if declared_size < 0:
                        raise ValueError
                    if declared_size > maximum:
                        await _send_json(send, 413, "REQUEST_TOO_LARGE", "The request is too large")
                        return
                except ValueError:
                    await _send_json(send, 400, "VALIDATION_ERROR", "Invalid Content-Length")
                    return
            received = 0

            async def bounded_receive() -> Message:
                nonlocal received
                message = await receive()
                if message["type"] == "http.request":
                    received += len(message.get("body", b""))
                    if received > maximum:
                        raise RequestTooLarge
                return message

            try:
                await self.app(scope, bounded_receive, send)
            except RequestTooLarge:
                await _send_json(send, 413, "REQUEST_TOO_LARGE", "The request is too large")
            return
        await self.app(scope, receive, send)


class RequestTooLarge(Exception):
    pass


class SecurityHeadersMiddleware:
    def __init__(self, app: ASGIApp, settings: Settings) -> None:
        self.app = app
        self.settings = settings

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                managed_headers = {
                    b"content-security-policy",
                    b"x-content-type-options",
                    b"referrer-policy",
                    b"x-frame-options",
                    b"permissions-policy",
                    b"cross-origin-resource-policy",
                    b"strict-transport-security",
                }
                headers = [
                    (key, value)
                    for key, value in message.get("headers", [])
                    if key.lower() not in managed_headers
                ]
                if str(scope.get("path", "")).rstrip("/") == "/docs":
                    content_security_policy = (
                        b"default-src 'self'; "
                        b"img-src 'self' https://fastapi.tiangolo.com; "
                        b"style-src 'self' https://cdn.jsdelivr.net; "
                        b"script-src 'self' https://cdn.jsdelivr.net "
                        b"'sha256-QOOQu4W1oxGqd2nbXbxiA1Di6OHQOLQD+o+G9oWL8YY='; "
                        b"connect-src 'self' https://cdn.jsdelivr.net; "
                        b"object-src 'none'; base-uri 'none'; form-action 'self'; "
                        b"frame-ancestors 'none'"
                    )
                else:
                    content_security_policy = (
                        b"default-src 'self'; img-src 'self'; style-src 'self'; "
                        b"script-src 'self' https://cdn.jsdelivr.net; connect-src 'self'; "
                        b"object-src 'none'; base-uri 'none'; form-action 'self'; "
                        b"frame-ancestors 'none'"
                    )
                headers.extend(
                    [
                        (b"content-security-policy", content_security_policy),
                        (b"x-content-type-options", b"nosniff"),
                        (b"referrer-policy", b"no-referrer"),
                        (b"x-frame-options", b"DENY"),
                        (b"permissions-policy", b"camera=(), microphone=(), geolocation=()"),
                        (b"cross-origin-resource-policy", b"same-origin"),
                    ]
                )
                if str(scope.get("path", "")).startswith("/admin"):
                    headers.append((b"cache-control", b"no-store"))
                if self.settings.APP_ENV == "production":
                    headers.append(
                        (b"strict-transport-security", b"max-age=31536000; includeSubDomains")
                    )
                message["headers"] = headers
            await send(message)

        await self.app(scope, receive, send_with_headers)
