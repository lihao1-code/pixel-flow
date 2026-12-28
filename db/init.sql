CREATE TABLE IF NOT EXISTS batches (
    id UUID PRIMARY KEY,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    params JSONB NOT NULL,
    total INTEGER NOT NULL CHECK (total BETWEEN 1 AND 20),
    upload_complete BOOLEAN NOT NULL DEFAULT false,
    error TEXT
);
CREATE TABLE IF NOT EXISTS images (
    id UUID PRIMARY KEY,
    batch_id UUID NOT NULL REFERENCES batches(id),
    position INTEGER NOT NULL,
    original_name TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('pending','queued','processing','succeeded','failed')),
    error TEXT,
    original_path TEXT,
    original_format TEXT,
    original_width INTEGER,
    original_height INTEGER,
    original_bytes BIGINT,
    result_path TEXT,
    result_format TEXT,
    result_width INTEGER,
    result_height INTEGER,
    result_bytes BIGINT,
    worker_id TEXT,
    started_at TIMESTAMPTZ,
    finished_at TIMESTAMPTZ,
    duration_ms INTEGER,
    encoding JSONB,
    UNIQUE(batch_id, position)
);
CREATE INDEX IF NOT EXISTS images_batch ON images(batch_id, position);
CREATE INDEX IF NOT EXISTS batches_recent ON batches(created_at DESC);
