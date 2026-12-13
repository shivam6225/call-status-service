from datetime import datetime, timedelta, timezone
import logging
from pathlib import Path

import pytest
from pydantic import ValidationError

from call_status_service.core import configure_logging
from call_status_service.domain import CallStatus, outranks
from call_status_service.models import WebhookEventIn


def test_higher_rank_always_wins_regardless_of_timestamp() -> None:
    t_early = datetime(2024, 1, 15, 10, 0, 0, tzinfo=timezone.utc)
    t_late = t_early + timedelta(minutes=5)

    assert outranks(
        CallStatus.COMPLETED, t_early, "evt_1",
        CallStatus.IN_PROGRESS, t_late, "evt_9",
    )
    assert not outranks(
        CallStatus.IN_PROGRESS, t_late, "evt_9",
        CallStatus.COMPLETED, t_early, "evt_1",
    )


def test_equal_rank_uses_later_timestamp() -> None:
    t1 = datetime(2024, 1, 15, 10, 0, 0, tzinfo=timezone.utc)
    t2 = t1 + timedelta(seconds=1)

    assert outranks(
        CallStatus.FAILED, t2, "evt_a",
        CallStatus.COMPLETED, t1, "evt_z",
    )
    assert not outranks(
        CallStatus.COMPLETED, t1, "evt_z",
        CallStatus.FAILED, t2, "evt_a",
    )


def test_equal_rank_and_timestamp_uses_lexical_event_id() -> None:
    ts = datetime(2024, 1, 15, 10, 0, 0, tzinfo=timezone.utc)

    assert outranks(
        CallStatus.COMPLETED, ts, "evt_b",
        CallStatus.FAILED, ts, "evt_a",
    )
    assert not outranks(
        CallStatus.FAILED, ts, "evt_a",
        CallStatus.COMPLETED, ts, "evt_b",
    )
    assert not outranks(
        CallStatus.COMPLETED, ts, "evt_a",
        CallStatus.COMPLETED, ts, "evt_a",
    )


def test_schema_normalizes_timezone_and_rejects_invalid_inputs() -> None:
    payload = WebhookEventIn(
        event_id=" evt_1 ",
        call_id=" call_1 ",
        status="in-progress",
        timestamp="2024-01-15T15:30:00+05:30",
    )
    assert payload.event_id == "evt_1"
    assert payload.call_id == "call_1"
    assert payload.timestamp == datetime(2024, 1, 15, 10, 0, 0, tzinfo=timezone.utc)

    with pytest.raises(ValidationError):
        WebhookEventIn(
            event_id="evt_2",
            call_id="call_1",
            status="busy",
            timestamp="2024-01-15T10:00:00Z",
        )

    with pytest.raises(ValidationError):
        WebhookEventIn(
            event_id="evt_3",
            call_id="call_1",
            status="ringing",
            timestamp="2024-01-15T10:00:00",  # naive datetime
        )


def test_configure_logging_writes_to_file(tmp_path: Path) -> None:
    log_path = tmp_path / "nested" / "app.log"
    configure_logging(level="INFO", log_file=str(log_path))

    test_logger = logging.getLogger("call_status_service.test")
    test_logger.info("file logging check")
    for handler in logging.getLogger("call_status_service").handlers:
        handler.flush()

    assert log_path.exists()
    assert "file logging check" in log_path.read_text(encoding="utf-8")
