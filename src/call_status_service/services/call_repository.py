from datetime import datetime, timezone
import logging
from typing import Any

from psycopg import AsyncConnection
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from call_status_service.domain import CallStatus, IngestResult, outranks
from call_status_service.models import CallStateOut, WebhookEventIn

logger = logging.getLogger(__name__)


class DuplicateConflictError(Exception):
    """Raised when an existing event_id is replayed with a different payload."""


class CallRepository:
    """PostgreSQL persistence for immutable call_events and current-state calls pointer."""

    async def ingest_event(
        self,
        conn: AsyncConnection[Any],
        provider: str,
        event: WebhookEventIn,
    ) -> IngestResult:
        """Persist event atomically and update the call pointer if the new event wins."""
        async with conn.transaction():
            inserted = await self._insert_event_if_new(conn, provider, event)
            if not inserted:
                await self._verify_duplicate_matches(conn, provider, event)
                return IngestResult.DUPLICATE

            return await self._advance_call_state_if_higher(conn, provider, event)

    async def get_call_state(
        self,
        conn: AsyncConnection[Any],
        provider: str,
        call_id: str,
    ) -> CallStateOut | None:
        """Fetch current call state by joining the calls pointer to its winning event."""
        async with conn.cursor(row_factory=dict_row) as cur:
            await cur.execute(
                """
                SELECT
                    c.provider,
                    c.call_id,
                    ce.status,
                    ce.event_timestamp,
                    c.winning_event_id AS source_event_id,
                    ce.metadata,
                    c.updated_at
                FROM calls c
                JOIN call_events ce
                  ON ce.provider = c.provider
                 AND ce.event_id = c.winning_event_id
                WHERE c.provider = %s
                  AND c.call_id = %s
                """,
                (provider, call_id),
            )
            row = await cur.fetchone()
            if row is None:
                return None
            return CallStateOut(
                provider=row["provider"],
                call_id=row["call_id"],
                status=CallStatus(row["status"]),
                event_timestamp=row["event_timestamp"].astimezone(timezone.utc),
                source_event_id=row["source_event_id"],
                metadata=row["metadata"],
                updated_at=row["updated_at"].astimezone(timezone.utc),
            )

    async def _insert_event_if_new(
        self,
        conn: AsyncConnection[Any],
        provider: str,
        event: WebhookEventIn,
    ) -> bool:
        async with conn.cursor() as cur:
            await cur.execute(
                """
                INSERT INTO call_events (
                    provider, event_id, call_id, status, event_timestamp, metadata
                )
                VALUES (%s, %s, %s, %s, %s, %s)
                ON CONFLICT (provider, event_id) DO NOTHING
                RETURNING event_id
                """,
                (
                    provider,
                    event.event_id,
                    event.call_id,
                    event.status.value,
                    event.timestamp,
                    Jsonb(event.metadata),
                ),
            )
            return await cur.fetchone() is not None

    async def _verify_duplicate_matches(
        self,
        conn: AsyncConnection[Any],
        provider: str,
        event: WebhookEventIn,
    ) -> None:
        async with conn.cursor(row_factory=dict_row) as cur:
            await cur.execute(
                """
                SELECT call_id, status, event_timestamp, metadata
                FROM call_events
                WHERE provider = %s AND event_id = %s
                """,
                (provider, event.event_id),
            )
            existing = await cur.fetchone()

        if existing is None:
            raise RuntimeError("Conflicting call_events row disappeared unexpectedly")

        existing_ts: datetime = existing["event_timestamp"].astimezone(timezone.utc)
        matches = (
            existing["call_id"] == event.call_id
            and existing["status"] == event.status.value
            and existing_ts == event.timestamp
            and existing["metadata"] == event.metadata
        )
        if not matches:
            logger.warning(
                "Conflicting duplicate webhook provider=%s event_id=%s incoming_call_id=%s existing_call_id=%s",
                provider,
                event.event_id,
                event.call_id,
                existing["call_id"],
            )
            raise DuplicateConflictError(
                f"event_id '{event.event_id}' already exists for provider '{provider}' with different payload"
            )

    async def _advance_call_state_if_higher(
        self,
        conn: AsyncConnection[Any],
        provider: str,
        event: WebhookEventIn,
    ) -> IngestResult:
        current = await self._lock_current_winner(conn, provider, event.call_id)
        if current is None:
            inserted_initial = await self._try_insert_initial_call(
                conn, provider, event.call_id, event.event_id
            )
            if inserted_initial:
                return IngestResult.APPLIED
            # Another transaction won the cold-start insert; lock and compare against it.
            current = await self._lock_current_winner(conn, provider, event.call_id)
            if current is None:
                raise RuntimeError("calls row missing after INSERT ON CONFLICT")

        if not outranks(
            event.status,
            event.timestamp,
            event.event_id,
            CallStatus(current["status"]),
            current["event_timestamp"].astimezone(timezone.utc),
            current["event_id"],
        ):
            return IngestResult.RECORDED_NOT_CURRENT

        async with conn.cursor() as cur:
            await cur.execute(
                """
                UPDATE calls
                SET winning_event_id = %s,
                    updated_at = NOW()
                WHERE provider = %s
                  AND call_id = %s
                """,
                (event.event_id, provider, event.call_id),
            )
        return IngestResult.APPLIED

    async def _lock_current_winner(
        self,
        conn: AsyncConnection[Any],
        provider: str,
        call_id: str,
    ) -> dict[str, Any] | None:
        async with conn.cursor(row_factory=dict_row) as cur:
            await cur.execute(
                """
                SELECT ce.status, ce.event_timestamp, ce.event_id
                FROM calls c
                JOIN call_events ce
                  ON ce.provider = c.provider
                 AND ce.event_id = c.winning_event_id
                WHERE c.provider = %s
                  AND c.call_id = %s
                FOR UPDATE OF c
                """,
                (provider, call_id),
            )
            return await cur.fetchone()

    async def _try_insert_initial_call(
        self,
        conn: AsyncConnection[Any],
        provider: str,
        call_id: str,
        event_id: str,
    ) -> bool:
        async with conn.cursor() as cur:
            await cur.execute(
                """
                INSERT INTO calls (provider, call_id, winning_event_id)
                VALUES (%s, %s, %s)
                ON CONFLICT (provider, call_id) DO NOTHING
                RETURNING winning_event_id
                """,
                (provider, call_id, event_id),
            )
            return await cur.fetchone() is not None
