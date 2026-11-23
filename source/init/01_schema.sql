-- Source OLTP schema for the StreamPulse video platform.
-- Every table carries updated_at: the pipeline extracts incrementally on it.

CREATE TABLE IF NOT EXISTS users (
    user_id     BIGINT PRIMARY KEY,
    email       TEXT        NOT NULL,
    full_name   TEXT        NOT NULL,
    country     CHAR(2)     NOT NULL,
    birth_year  INT,
    plan        TEXT        NOT NULL CHECK (plan IN ('free', 'basic', 'standard', 'premium')),
    signup_ts   TIMESTAMPTZ NOT NULL,
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS content (
    content_id    BIGINT PRIMARY KEY,
    title         TEXT    NOT NULL,
    content_type  TEXT    NOT NULL,
    genre         TEXT    NOT NULL,
    release_year  INT     NOT NULL,
    duration_sec  INT     NOT NULL CHECK (duration_sec > 0),
    language      TEXT    NOT NULL,
    is_original   BOOLEAN NOT NULL,
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS subscriptions (
    subscription_id BIGINT PRIMARY KEY,
    user_id         BIGINT       NOT NULL REFERENCES users (user_id),
    plan            TEXT         NOT NULL,
    monthly_price   NUMERIC(6,2) NOT NULL,
    status          TEXT         NOT NULL CHECK (status IN ('active', 'cancelled')),
    start_date      DATE         NOT NULL,
    end_date        DATE,
    updated_at      TIMESTAMPTZ  NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS watch_events (
    event_id      BIGSERIAL PRIMARY KEY,
    session_id    UUID        NOT NULL,
    user_id       BIGINT      NOT NULL REFERENCES users (user_id),
    content_id    BIGINT      NOT NULL REFERENCES content (content_id),
    event_type    TEXT        NOT NULL CHECK (event_type IN ('play', 'pause', 'resume', 'stop', 'complete')),
    event_ts      TIMESTAMPTZ NOT NULL,
    position_sec  INT         NOT NULL,
    device        TEXT        NOT NULL,
    country       CHAR(2)     NOT NULL,
    bitrate_kbps  INT         NOT NULL,
    buffering_ms  INT         NOT NULL,
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS ix_users_updated_at         ON users (updated_at);
CREATE INDEX IF NOT EXISTS ix_content_updated_at       ON content (updated_at);
CREATE INDEX IF NOT EXISTS ix_subscriptions_updated_at ON subscriptions (updated_at);
CREATE INDEX IF NOT EXISTS ix_watch_events_updated_at  ON watch_events (updated_at);
