from fastapi import APIRouter, HTTPException, status

from call_status_service.dependencies import CallServiceDep, DbConnDep, ValidProvider
from call_status_service.models import WebhookEventIn, WebhookEventOut
from call_status_service.services import DuplicateConflictError

router = APIRouter(tags=["events"])


@router.post("/providers/{provider}/events", response_model=WebhookEventOut)
async def ingest_event(
    provider: ValidProvider,
    payload: WebhookEventIn,
    conn: DbConnDep,
    service: CallServiceDep,
) -> WebhookEventOut:
    """Ingest a provider webhook event, handling duplicates and out-of-order arrivals."""
    try:
        return await service.ingest_event(conn, provider, payload)
    except DuplicateConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
