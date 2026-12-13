from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, Field, field_validator

from call_status_service.domain import CallStatus, IngestResult


def _require_non_blank(value: str, field_name: str) -> str:
    stripped = value.strip()
    if not stripped:
        raise ValueError(f"{field_name} must not be blank")
    return stripped


class WebhookEventIn(BaseModel):
    """Incoming telephony webhook payload."""

    event_id: str
    call_id: str
    status: CallStatus
    timestamp: datetime
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("event_id", "call_id")
    @classmethod
    def validate_identifiers(cls, value: str, info: Any) -> str:
        return _require_non_blank(value, info.field_name)

    @field_validator("timestamp")
    @classmethod
    def require_tz_and_normalize_utc(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("timestamp must include a timezone offset or 'Z'")
        return value.astimezone(timezone.utc)


class WebhookEventOut(BaseModel):
    """Response returned after ingesting a webhook event."""

    event_id: str
    result: IngestResult
