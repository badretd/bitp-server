import asyncio

from httpx import ASGITransport, AsyncClient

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
