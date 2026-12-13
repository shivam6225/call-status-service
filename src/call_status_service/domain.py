from datetime import datetime
from enum import StrEnum


class CallStatus(StrEnum):
    """Supported telephony call lifecycle statuses."""

    INITIATED = "initiated"
    RINGING = "ringing"
    IN_PROGRESS = "in-progress"
    COMPLETED = "completed"
    FAILED = "failed"


class IngestResult(StrEnum):
    """Outcome of processing an incoming webhook event."""

    APPLIED = "applied"
    RECORDED_NOT_CURRENT = "recorded_not_current"
    DUPLICATE = "duplicate"


# Ordering rank kept purely in application code so rules can evolve without DB migrations.
STATUS_RANK: dict[CallStatus, int] = {
    CallStatus.INITIATED: 1,
    CallStatus.RINGING: 2,
    CallStatus.IN_PROGRESS: 3,
    CallStatus.COMPLETED: 4,
    CallStatus.FAILED: 4,
}


def event_sort_key(
    status: CallStatus,
    event_timestamp: datetime,
    event_id: str,
) -> tuple[int, datetime, str]:
    """Return the deterministic comparison tuple (rank, timestamp, event_id)."""
    return (STATUS_RANK[status], event_timestamp, event_id)


def outranks(
    candidate_status: CallStatus,
    candidate_timestamp: datetime,
    candidate_event_id: str,
    current_status: CallStatus,
    current_timestamp: datetime,
    current_event_id: str,
) -> bool:
    """Return True if the candidate event strictly outranks the current winning event."""
    return event_sort_key(
        candidate_status, candidate_timestamp, candidate_event_id
    ) > event_sort_key(
        current_status, current_timestamp, current_event_id
    )
