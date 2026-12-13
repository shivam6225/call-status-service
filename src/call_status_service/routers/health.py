from fastapi import APIRouter, HTTPException, status

from call_status_service.core import check_db_health
from call_status_service.dependencies import DbPoolDep
from call_status_service.models import HealthOut

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthOut)
async def health(pool: DbPoolDep) -> HealthOut:
    """Return service and PostgreSQL readiness."""
    healthy = await check_db_health(pool)
    if not healthy:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database unavailable",
        )
    return HealthOut(status="ok")
