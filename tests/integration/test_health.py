import asyncio

from httpx import ASGITransport, AsyncClient, Response

from app.main import create_app


def test_shallow_health_does_not_require_database() -> None:
    async def request_health() -> object:
        app = create_app()
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.get("/api/v1/health")

    response = asyncio.run(request_health())
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
    assert "strict-transport-security" not in response.headers


def test_api_failures_and_oversized_requests_are_safe() -> None:
    async def exercise() -> tuple[Response, Response]:
        app = create_app()

        @app.get("/api/v1/explode")
        async def explode() -> None:
            raise RuntimeError("private implementation detail")

        transport = ASGITransport(app=app, raise_app_exceptions=False)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            failure = await client.get("/api/v1/explode")
            oversized = await client.post(
                "/api/v1/submissions", content=b"", headers={"Content-Length": "999999999"}
            )
            return failure, oversized

    failure, oversized = asyncio.run(exercise())
    assert failure.status_code == 500
    assert failure.json()["error"] == {
        "code": "INTERNAL_ERROR",
        "message": "An internal error occurred",
        "details": {},
    }
    assert "private implementation detail" not in failure.text
    assert oversized.status_code == 413
    assert oversized.json()["error"]["code"] == "REQUEST_TOO_LARGE"
