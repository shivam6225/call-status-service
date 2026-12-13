from typing import Any

from psycopg import AsyncConnection

from call_status_service.models import CallStateOut, WebhookEventIn, WebhookEventOut
from call_status_service.services.call_repository import CallRepository


class CallNotFoundError(Exception):
    """Raised when no call state exists for the given provider and call_id."""


class CallService:
    """Application service coordinating webhook ingestion and call state queries."""

    def __init__(self, repository: CallRepository) -> None:
        self._repository = repository

    async def ingest_event(
        self,
        conn: AsyncConnection[Any],
        provider: str,
        payload: WebhookEventIn,
    ) -> WebhookEventOut:
        """Process an incoming webhook event and return the ingestion outcome."""
        result = await self._repository.ingest_event(conn, provider, payload)
        return WebhookEventOut(event_id=payload.event_id, result=result)

    async def get_call_state(
        self,
        conn: AsyncConnection[Any],
        provider: str,
        call_id: str,
    ) -> CallStateOut:
        """Retrieve current call state or raise CallNotFoundError."""
        state = await self._repository.get_call_state(conn, provider, call_id)
        if state is None:
            raise CallNotFoundError(
                f"Call '{call_id}' not found for provider '{provider}'"
            )
        return state
