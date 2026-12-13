from fastapi import APIRouter, HTTPException, status

from call_status_service.dependencies import (
    CallServiceDep,
    DbConnDep,
    ValidCallId,
    ValidProvider,
)
from call_status_service.models import CallStateOut
from call_status_service.services import CallNotFoundError

router = APIRouter(tags=["calls"])


@router.get("/providers/{provider}/calls/{call_id}", response_model=CallStateOut)
async def get_call_state(
    provider: ValidProvider,
    call_id: ValidCallId,
    conn: DbConnDep,
    service: CallServiceDep,
) -> CallStateOut:
    """Return the current winning state for a call."""
    try:
        return await service.get_call_state(conn, provider, call_id)
    except CallNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
