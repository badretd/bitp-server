from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.router import api_router
from app.lifespan import lifespan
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

    return application


app = create_app()
