from fastapi import APIRouter

from app.api.health import router as health_router
from app.api.public import router as public_router
from app.api.submissions import router as submissions_router

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(health_router)
api_router.include_router(public_router)
api_router.include_router(submissions_router)
