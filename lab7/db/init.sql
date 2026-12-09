CREATE TABLE IF NOT EXISTS counters (
    name text PRIMARY KEY,
    value bigint NOT NULL DEFAULT 0
);
INSERT INTO counters(name, value) VALUES ('visits', 0) ON CONFLICT (name) DO NOTHING;

CREATE TABLE IF NOT EXISTS job_runs (
    slot bigint PRIMARY KEY,
    instance_id text NOT NULL,
    started_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
