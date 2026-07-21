from typing import Any

from fastapi.responses import JSONResponse


def api_error(status_code: int, code: str, message: str, **details: Any) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"error": {"code": code, "message": message, "details": details}},
    )
