import asyncio

import httpx
import psycopg


async def test_health_endpoint(client: httpx.AsyncClient) -> None:
    resp = await client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


async def test_in_order_lifecycle_and_query(client: httpx.AsyncClient) -> None:
    events = [
        ("evt_1", "initiated", "2024-01-15T10:00:00Z", {"attempt": 1}),
        ("evt_2", "ringing", "2024-01-15T10:00:05Z", {"attempt": 1}),
        ("evt_3", "in-progress", "2024-01-15T10:00:10Z", {"answered": True}),
        ("evt_4", "completed", "2024-01-15T10:01:00Z", {"duration_sec": 50}),
    ]

    for event_id, status, ts, meta in events:
        resp = await client.post(
            "/providers/twilio/events",
            json={
                "event_id": event_id,
                "call_id": "call_100",
                "status": status,
                "timestamp": ts,
                "metadata": meta,
            },
        )
        assert resp.status_code == 200
        assert resp.json() == {"event_id": event_id, "result": "applied"}

    state = await client.get("/providers/twilio/calls/call_100")
    assert state.status_code == 200
    body = state.json()
    assert body["provider"] == "twilio"
    assert body["call_id"] == "call_100"
    assert body["status"] == "completed"
    assert body["event_timestamp"] == "2024-01-15T10:01:00Z"
    assert body["source_event_id"] == "evt_4"
    assert body["metadata"] == {"duration_sec": 50}
    assert body["updated_at"] is not None


async def test_out_of_order_events_do_not_regress_or_bump_updated_at(
    client: httpx.AsyncClient,
) -> None:
    r1 = await client.post(
        "/providers/twilio/events",
        json={
            "event_id": "evt_done",
            "call_id": "call_ooo",
            "status": "completed",
            "timestamp": "2024-01-15T10:30:00Z",
            "metadata": {"duration": 120},
        },
    )
    assert r1.status_code == 200
    assert r1.json() == {"event_id": "evt_done", "result": "applied"}

    initial_state = (await client.get("/providers/twilio/calls/call_ooo")).json()

    r2 = await client.post(
        "/providers/twilio/events",
        json={
            "event_id": "evt_prog",
            "call_id": "call_ooo",
            "status": "in-progress",
            "timestamp": "2024-01-15T10:35:00Z",  # even with a later timestamp, rank 3 < rank 4
            "metadata": {"note": "late arrival"},
        },
    )
    assert r2.status_code == 200
    assert r2.json() == {"event_id": "evt_prog", "result": "recorded_not_current"}

    after_state = (await client.get("/providers/twilio/calls/call_ooo")).json()
    assert after_state == initial_state


async def test_equal_rank_tiebreakers_timestamp_then_event_id(
    client: httpx.AsyncClient,
) -> None:
    # 1. completed at 10:00:00 arrives first
    r1 = await client.post(
        "/providers/plivo/events",
        json={
            "event_id": "evt_a",
            "call_id": "call_tie",
            "status": "completed",
            "timestamp": "2024-01-15T10:00:00Z",
        },
    )
    assert r1.json()["result"] == "applied"

    # 2. failed at same timestamp with lexically greater event_id ("evt_b" > "evt_a") wins
    r2 = await client.post(
        "/providers/plivo/events",
        json={
            "event_id": "evt_b",
            "call_id": "call_tie",
            "status": "failed",
            "timestamp": "2024-01-15T10:00:00Z",
        },
    )
    assert r2.json()["result"] == "applied"

    # 3. completed at same timestamp with lexically smaller event_id ("evt_0" < "evt_b") loses
    r3 = await client.post(
        "/providers/plivo/events",
        json={
            "event_id": "evt_0",
            "call_id": "call_tie",
            "status": "completed",
            "timestamp": "2024-01-15T10:00:00Z",
        },
    )
    assert r3.json()["result"] == "recorded_not_current"

    # 4. completed at later timestamp wins even with smaller event_id
    r4 = await client.post(
        "/providers/plivo/events",
        json={
            "event_id": "evt_00",
            "call_id": "call_tie",
            "status": "completed",
            "timestamp": "2024-01-15T10:00:01Z",
        },
    )
    assert r4.json()["result"] == "applied"

    state = (await client.get("/providers/plivo/calls/call_tie")).json()
    assert state["source_event_id"] == "evt_00"
    assert state["status"] == "completed"


async def test_duplicate_replay_and_conflicting_payload(
    client: httpx.AsyncClient,
    database_url: str,
) -> None:
    payload = {
        "event_id": "evt_dup",
        "call_id": "call_dup",
        "status": "ringing",
        "timestamp": "2024-01-15T10:00:00Z",
        "metadata": {"b": 2, "a": 1},
    }
    first = await client.post("/providers/twilio/events", json=payload)
    assert first.status_code == 200
    assert first.json() == {"event_id": "evt_dup", "result": "applied"}

    # Exact replay (even with different key order in JSON and equivalent +00:00 offset)
    replay = await client.post(
        "/providers/twilio/events",
        json={
            "event_id": "evt_dup",
            "call_id": "call_dup",
            "status": "ringing",
            "timestamp": "2024-01-15T10:00:00+00:00",
            "metadata": {"a": 1, "b": 2},
        },
    )
    assert replay.status_code == 200
    assert replay.json() == {"event_id": "evt_dup", "result": "duplicate"}

    # Conflicting payload for same event_id returns 409
    conflict = await client.post(
        "/providers/twilio/events",
        json={**payload, "status": "completed"},
    )
    assert conflict.status_code == 409

    with psycopg.connect(database_url) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM call_events WHERE event_id = 'evt_dup'")
            assert cur.fetchone()[0] == 1


async def test_provider_scoping_and_404_and_422(client: httpx.AsyncClient) -> None:
    await client.post(
        "/providers/twilio/events",
        json={
            "event_id": "evt_shared",
            "call_id": "call_shared",
            "status": "completed",
            "timestamp": "2024-01-15T10:00:00Z",
        },
    )
    await client.post(
        "/providers/exotel/events",
        json={
            "event_id": "evt_shared",
            "call_id": "call_shared",
            "status": "initiated",
            "timestamp": "2024-01-15T10:00:00Z",
        },
    )

    twilio_state = (await client.get("/providers/twilio/calls/call_shared")).json()
    exotel_state = (await client.get("/providers/exotel/calls/call_shared")).json()
    assert twilio_state["status"] == "completed"
    assert exotel_state["status"] == "initiated"

    not_found = await client.get("/providers/twilio/calls/does_not_exist")
    assert not_found.status_code == 404

    invalid_status = await client.post(
        "/providers/twilio/events",
        json={
            "event_id": "evt_bad",
            "call_id": "call_bad",
            "status": "unknown-status",
            "timestamp": "2024-01-15T10:00:00Z",
        },
    )
    assert invalid_status.status_code == 422


async def test_concurrent_out_of_order_and_duplicate_burst(
    client: httpx.AsyncClient,
) -> None:
    events = [
        {"event_id": "evt_1", "call_id": "call_race", "status": "initiated", "timestamp": "2024-01-15T10:00:01Z"},
        {"event_id": "evt_2", "call_id": "call_race", "status": "ringing", "timestamp": "2024-01-15T10:00:02Z"},
        {"event_id": "evt_3", "call_id": "call_race", "status": "in-progress", "timestamp": "2024-01-15T10:00:03Z"},
        {"event_id": "evt_4", "call_id": "call_race", "status": "completed", "timestamp": "2024-01-15T10:00:04Z"},
        {"event_id": "evt_4", "call_id": "call_race", "status": "completed", "timestamp": "2024-01-15T10:00:04Z"},
        {"event_id": "evt_2", "call_id": "call_race", "status": "ringing", "timestamp": "2024-01-15T10:00:02Z"},
    ]

    responses = await asyncio.gather(
        *(client.post("/providers/twilio/events", json=e) for e in events)
    )
    assert all(r.status_code == 200 for r in responses)

    results = [r.json()["result"] for r in responses]
    assert results.count("duplicate") == 2

    state = (await client.get("/providers/twilio/calls/call_race")).json()
    assert state["status"] == "completed"
    assert state["source_event_id"] == "evt_4"
