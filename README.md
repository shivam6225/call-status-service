# Call Status Service

A FastAPI + PostgreSQL service for ingesting telephony call-status webhooks that may arrive **out of order** or **duplicated**, while exposing an accurate current state per call.

## Quick Start (Single Command)

```bash
docker compose up --build
```

This starts:
- `db` (`postgres:16-alpine`) with a readiness healthcheck
- `api` (Python 3.12 + FastAPI) which applies SQL migrations (`migrations/001_init.sql`) and listens on `http://localhost:8000`

Verify health:
```bash
curl http://localhost:8000/health
```

---

## API Usage

### 1. Ingest a Webhook Event
`POST /providers/{provider}/events`

```bash
curl -X POST http://localhost:8000/providers/twilio/events \
  -H "Content-Type: application/json" \
  -d '{
    "event_id": "evt_abc123",
    "call_id": "call_xyz",
    "status": "completed",
    "timestamp": "2024-01-15T10:30:00Z",
    "metadata": {"duration_sec": 42}
  }'
```

Response (`200 OK`):
```json
{
  "event_id": "evt_abc123",
  "result": "applied"
}
```

`result` values:
- `applied`: event created or updated the current winning state for the call.
- `recorded_not_current`: new event stored in `call_events`, but an equal-or-higher existing event already explains the call's current state.
- `duplicate`: exact replay of a previously recorded `(provider, event_id)`.

Error codes:
- `409 Conflict`: same `(provider, event_id)` previously recorded with a different payload.
- `422 Unprocessable Entity`: unknown status, blank identifier, or naive timestamp (missing timezone offset / `Z`).

### 2. Query Current Call State
`GET /providers/{provider}/calls/{call_id}`

```bash
curl http://localhost:8000/providers/twilio/calls/call_xyz
```

Response (`200 OK`):
```json
{
  "provider": "twilio",
  "call_id": "call_xyz",
  "status": "completed",
  "event_timestamp": "2024-01-15T10:30:00Z",
  "source_event_id": "evt_abc123",
  "metadata": {"duration_sec": 42},
  "updated_at": "2024-01-15T10:30:01.123456Z"
}
```

Returns `404 Not Found` if no events exist for `(provider, call_id)`.

---

## How Duplicates & Ordering Are Handled

### Data Model (Two Normalized Tables)
1. **`call_events` (immutable event log):** `(provider, event_id)` primary key, `call_id`, `status`, `event_timestamp` (UTC), `metadata` (`JSONB`), `received_at`.
2. **`calls` (current-state pointer):** `(provider, call_id)` primary key, `winning_event_id` (FK to `call_events`), `updated_at`.
   - `calls` stores **only** the pointer to the winning event rather than duplicating `status`, `event_timestamp`, or `metadata`. Querying a call joins `calls` with `call_events` on primary keys.
   - `status_rank` is kept in Python (`domain.py`) rather than persisted in the DB so ranking rules can change without schema migrations or backfills.

### Duplicate Handling
- `(provider, event_id)` is enforced as the primary key on `call_events`.
- On ingest, `INSERT INTO call_events ... ON CONFLICT (provider, event_id) DO NOTHING` atomically detects replays, even under concurrent delivery.
- On conflict, the stored row is compared against the incoming payload (`call_id`, `status`, UTC `timestamp`, `metadata`):
  - Exact match -> `200 OK` with `result: "duplicate"` (`calls` and `updated_at` are untouched).
  - Mismatch -> `409 Conflict` (protects immutable event history from ID reuse or payload corruption).

### Out-of-Order & Concurrency Handling
- Each status has a progression rank:
  - `initiated`: `1`
  - `ringing`: `2`
  - `in-progress`: `3`
  - `completed` / `failed`: `4`
- Between two events for the same `(provider, call_id)`, the winner is chosen deterministically by comparing `(status_rank, event_timestamp, event_id)`:
  1. Higher `status_rank` wins.
  2. Equal rank -> later `event_timestamp` wins.
  3. Equal rank and timestamp -> lexicographically greater `event_id` wins.
- Inside a single PostgreSQL transaction, the service locks the call's pointer row via `SELECT ... FROM calls c JOIN call_events ce ... FOR UPDATE OF c` (handling simultaneous first-arrival races with `INSERT ... ON CONFLICT DO NOTHING` + re-lock). `calls.winning_event_id` and `calls.updated_at` are updated **only** when the new event strictly outranks the current winner.

---

## Project Structure

| Path | Responsibility |
| :--- | :--- |
| `migrations/001_init.sql` | PostgreSQL schema (`call_events`, `calls`) |
| `src/call_status_service/main.py` | FastAPI app factory, logging setup, request middleware, pool lifespan |
| `src/call_status_service/config.py` | Environment configuration (`DATABASE_URL`, `LOG_LEVEL`, `LOG_FILE`, pool sizing) |
| `src/call_status_service/core/` | Infrastructure (`db.py` async pool & health check, `logging_config.py` stdout + rotating `logs/app.log`) |
| `src/call_status_service/migrate.py` | Idempotent SQL migration runner |
| `src/call_status_service/domain.py` | `CallStatus`, `STATUS_RANK`, `IngestResult`, and `outranks()` |
| `src/call_status_service/models/` | Pydantic request/response schemas (`events`, `calls`, `health`) |
| `src/call_status_service/dependencies/` | FastAPI `Depends()` providers & path parameter validators |
| `src/call_status_service/services/` | `CallService` orchestration & `CallRepository` SQL transactions |
| `src/call_status_service/routers/` | HTTP route handlers (`events`, `calls`, `health`) |
| `tests/` | Unit tests & PostgreSQL integration/concurrency tests |

---

## Running Tests

Run the full suite (unit tests + PostgreSQL integration & concurrency tests) against the Docker PostgreSQL instance:

```bash
docker compose up -d db
docker compose run --rm --no-deps \
  -v "$(pwd)/tests:/app/tests:ro" \
  -e TEST_DATABASE_URL="postgresql://bolna:bolna@db:5432/call_status" \
  api sh -c "pip install --no-cache-dir '.[dev]' && pytest -v"
```

---

## Known Gaps & Trade-offs

- **Ordering rule may not match provider truth:** Ranking via `(status_rank, event_timestamp, event_id)` is a deterministic heuristic—clock skew across provider webhooks, equal-rank terminal conflicts (`completed` vs `failed`), or provider-specific transition rules can differ from a provider's internal source of truth.
- **Missing events cannot be fixed by ordering:** Ordering ensures convergence across events that arrive, but if a webhook (e.g., the final `completed` event) is dropped permanently, the call remains at the highest status received until reconciled.
- **PostgreSQL is on the webhook critical path:** Each webhook synchronously runs a database transaction (`INSERT` + `SELECT ... FOR UPDATE` + `UPDATE`) before responding, so DB lock contention or latency directly impacts webhook response times.
- **Security is provider-specific and omitted:** Signature verification, replay-window checks, and read-API authentication vary by provider and are not enforced in this version.
- **Policy changes require a projection rebuild:** Keeping `status_rank` out of the database avoids migrations, but changing ranking rules only affects newly arriving events unless existing `calls.winning_event_id` pointers are recomputed from `call_events`.
- **Metadata is not aggregated:** `GET /providers/{provider}/calls/{call_id}` returns only the winning event's `metadata` rather than merging metadata fields emitted across earlier lifecycle events.

---

## What I Would Do With Extra Time

- **Authentication & authorization (per-provider verification):** Verify provider-specific HMAC webhook signatures and signing headers per `{provider}` route (using provider secrets/configs), alongside API key or JWT authz on call-query endpoints.
- **Event history endpoint:** Expose `GET /providers/{provider}/calls/{call_id}/events` (with pagination) to inspect the full immutable event timeline behind a call's resolved state.
- **Provider-specific sequence/version support:** Incorporate monotonic sequence numbers or event version fields where providers supply them (falling back to `(status_rank, event_timestamp, event_id)` when absent) for even stronger ordering guarantees.
- **Reconcile against provider APIs:** Add a periodic background reconciliation job to poll provider REST APIs for calls stuck in non-terminal states (`initiated`, `ringing`, `in-progress`) past expected thresholds when webhooks are dropped permanently.
- **Durable conflict investigation workflows:** Persist conflicting `409` payloads (same `(provider, event_id)` with mismatched fields) into a dedicated quarantine/audit table with alerting so operators can inspect provider bugs or ID-reuse incidents without blocking live ingestion.
- **Load testing and database tuning:** Benchmark concurrent webhook bursts (e.g., Locust/k6) against PostgreSQL to tune connection pool sizing, fillfactor/autovacuum on `calls`, and index coverage under realistic lock contention.
- **Explicit retention, archival, and deduplication policies:** Partition `call_events` by time for cold archival, and define explicit deduplication windows so `call_events` can be pruned/archived safely without losing recent replay protection.
- **Backup and restore checks and richer monitoring:** Automate pg_dump/PITR restore drills alongside Prometheus metrics (`applied`, `recorded_not_current`, `duplicate`, `conflict`, DB lock wait/latency histograms), structured JSON logs, and SLO alerts.
- **Queue only if measured traffic or provider ack deadlines justify it:** Keep synchronous single-transaction ingestion while latency and throughput fit DB capacity; introduce an async buffer (SQS/Kafka + worker) only if burst volume or tight provider webhook timeout budgets require decoupling ingestion from DB writes, keeping the same idempotent convergence logic in the consumer.
