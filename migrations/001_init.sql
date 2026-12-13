CREATE TABLE IF NOT EXISTS call_events (
    provider        TEXT NOT NULL,
    event_id        TEXT NOT NULL,
    call_id         TEXT NOT NULL,
    status          TEXT NOT NULL CHECK (
        status IN ('initiated', 'ringing', 'in-progress', 'completed', 'failed')
    ),
    event_timestamp TIMESTAMPTZ NOT NULL,
    metadata        JSONB NOT NULL DEFAULT '{}'::jsonb,
    received_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (provider, event_id)
);

CREATE INDEX IF NOT EXISTS idx_call_events_call
    ON call_events (provider, call_id, event_timestamp DESC);

CREATE TABLE IF NOT EXISTS calls (
    provider         TEXT NOT NULL,
    call_id          TEXT NOT NULL,
    winning_event_id TEXT NOT NULL,
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (provider, call_id),
    FOREIGN KEY (provider, winning_event_id)
        REFERENCES call_events (provider, event_id)
);
