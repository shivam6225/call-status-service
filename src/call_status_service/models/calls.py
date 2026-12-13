from datetime import datetime
from typing import Any

from pydantic import BaseModel

from call_status_service.domain import CallStatus


class CallStateOut(BaseModel):
    """Current resolved state of a call."""

    provider: str
    call_id: str
    status: CallStatus
    event_timestamp: datetime
    source_event_id: str
    metadata: dict[str, Any]
    updated_at: datetime
