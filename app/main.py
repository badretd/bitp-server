import logging
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.router import api_router
from app.config import get_settings
from app.hardening import RequestHardeningMiddleware, SecurityHeadersMiddleware, configure_logging
from app.lifespan import lifespan
from app.web.admin import router as admin_router
from app.web.admin_accounts import router as admin_accounts_router
from app.web.admin_management import router as admin_management_router
from app.web.auth import router as auth_router
from app.web.public import router as public_router


APP_DIR = Path(__file__).resolve().parent


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging()
    application = FastAPI(
        title="bitp server",
        version="0.1.0",
        description="API and website for the bitp digital traveler.",
        lifespan=lifespan,
    )
    # Resolve assets from the package instead of the process working directory. This
    # keeps CSS available when uvicorn is started by Docker, a service manager, or an IDE.
    application.mount("/static", StaticFiles(directory=APP_DIR / "static"), name="static")
    application.include_router(api_router)
    application.include_router(auth_router)
    application.include_router(admin_accounts_router)
    application.include_router(admin_management_router)
    application.include_router(admin_router)
    application.include_router(public_router)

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

    @application.exception_handler(Exception)
    async def unhandled_error(request: Request, exc: Exception) -> JSONResponse:
        logging.getLogger("bitp.error").exception(
            "unhandled request error",
            exc_info=exc,
            extra={"fields": {"method": request.method, "path": request.url.path}},
        )
        if request.url.path.startswith("/api/"):
            return JSONResponse(
                status_code=500,
                content={
                    "error": {
                        "code": "INTERNAL_ERROR",
                        "message": "An internal error occurred",
                        "details": {},
                    }
                },
            )
        return JSONResponse(status_code=500, content={"detail": "An internal error occurred"})

    application.add_middleware(RequestHardeningMiddleware, settings=settings)
    application.add_middleware(SecurityHeadersMiddleware, settings=settings)

    return application


app = create_app()
