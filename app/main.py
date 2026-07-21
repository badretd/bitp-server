from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.router import api_router
from app.lifespan import lifespan
from app.web.admin import router as admin_router
from app.web.admin_accounts import router as admin_accounts_router
from app.web.admin_management import router as admin_management_router
from app.web.auth import router as auth_router
from app.web.public import router as public_router


def create_app() -> FastAPI:
    application = FastAPI(
        title="bitp server",
        version="0.1.0",
        description="API and website for the bitp digital traveler.",
        lifespan=lifespan,
    )
    application.mount("/static", StaticFiles(directory="app/static"), name="static")
    application.include_router(api_router)
    application.include_router(auth_router)
    application.include_router(admin_accounts_router)
    application.include_router(admin_management_router)
    application.include_router(admin_router)
    application.include_router(public_router)

    @application.middleware("http")
    async def security_headers(request: Request, call_next):  # type: ignore[no-untyped-def]
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self'; style-src 'self'; "
            "script-src 'self' https://cdn.jsdelivr.net; "
            "base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Frame-Options"] = "DENY"
        if request.url.path.startswith("/admin"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @application.exception_handler(RequestValidationError)
    async def validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
        details = [
            {"field": ".".join(str(part) for part in error["loc"][1:]), "type": error["type"]}
            for error in exc.errors()
        ]
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": "VALIDATION_ERROR",
                    "message": "The request fields are invalid",
                    "details": {"fields": details},
                }
            },
        )

    return application


app = create_app()
