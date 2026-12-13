from fastapi import APIRouter

from call_status_service.routers.calls import router as calls_router
from call_status_service.routers.events import router as events_router
from call_status_service.routers.health import router as health_router

api_router = APIRouter()
api_router.include_router(health_router)
api_router.include_router(events_router)
api_router.include_router(calls_router)

__all__ = ["api_router"]
