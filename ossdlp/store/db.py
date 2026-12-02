"""SQLite access. One short-lived connection per operation, so it is safe to call from
the worker threads that Slack Bolt runs listeners on."""

from __future__ import annotations

import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

DB_PATH_ENV = "OSSDLP_DB_PATH"
DEFAULT_DB_PATH = "data/ossdlp.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS vault (
    id          TEXT PRIMARY KEY,
    created_at  TEXT NOT NULL,
    expires_at  TEXT NOT NULL,
    tool        TEXT NOT NULL,
    workspace   TEXT,
    channel     TEXT,
    message_ts  TEXT,
    user        TEXT,
    ciphertext  BLOB NOT NULL
);
CREATE INDEX IF NOT EXISTS vault_expires_at ON vault (expires_at);

CREATE TABLE IF NOT EXISTS audit (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    ts              TEXT NOT NULL,
    tool            TEXT NOT NULL,
    workspace       TEXT,
    channel         TEXT,
    user            TEXT,
    entity_type     TEXT,
    action          TEXT NOT NULL,
    result          TEXT NOT NULL,
    masked_snippet  TEXT,
    fingerprint     TEXT,
    detail          TEXT,
    attrs           TEXT,
    schema_version  INTEGER NOT NULL,
    prev_hash       TEXT NOT NULL,
    row_hash        TEXT NOT NULL
);

-- Processed Slack events, so a restart or a Slack retry never acts twice.
-- Holds ids and an HMAC digest only, never message text. Pruned after 30 days.
CREATE TABLE IF NOT EXISTS events (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at      TEXT NOT NULL,
    tool            TEXT NOT NULL,
    workspace       TEXT NOT NULL DEFAULT '',
    source_event_id TEXT,
    channel         TEXT NOT NULL,
    message_ts      TEXT NOT NULL,
    content_digest  TEXT NOT NULL,
    UNIQUE (tool, workspace, channel, message_ts, content_digest)
);
CREATE UNIQUE INDEX IF NOT EXISTS events_source_event_id
    ON events (tool, workspace, source_event_id) WHERE source_event_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS events_created_at ON events (created_at);

-- Messages the guard itself posted with the admin USER token (DM reposts). Those come
-- back as ordinary user messages, so they are recognised by (channel, ts) and skipped.
CREATE TABLE IF NOT EXISTS posted (
    tool        TEXT NOT NULL,
    workspace   TEXT NOT NULL DEFAULT '',
    channel     TEXT NOT NULL,
    ts          TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    PRIMARY KEY (tool, workspace, channel, ts)
);

-- Display names for ids (users, conversations, workspaces), display only. The audit
-- table keeps the ids, which are stable and part of the hash chain.
CREATE TABLE IF NOT EXISTS names (
    id          TEXT PRIMARY KEY,
    kind        TEXT NOT NULL,
    name        TEXT NOT NULL,
    fetched_at  TEXT NOT NULL
);

-- Access log: who touched originals or the dashboard, kept apart from detections.
-- Failed logins, lockouts, vault unlocks, restores and purges. Own hash chain.
CREATE TABLE IF NOT EXISTS access_log (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    ts              TEXT NOT NULL,
    tool            TEXT NOT NULL,
    actor           TEXT,
    action          TEXT NOT NULL,
    result          TEXT NOT NULL,
    target          TEXT,
    reason          TEXT,
    detail          TEXT,
    schema_version  INTEGER NOT NULL,
    prev_hash       TEXT NOT NULL,
    row_hash        TEXT NOT NULL
);

CREATE TRIGGER IF NOT EXISTS access_log_no_update BEFORE UPDATE ON access_log
BEGIN SELECT RAISE(ABORT, 'access log is append-only'); END;

CREATE TRIGGER IF NOT EXISTS access_log_no_delete BEFORE DELETE ON access_log
BEGIN SELECT RAISE(ABORT, 'access log is append-only'); END;

CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON audit
BEGIN SELECT RAISE(ABORT, 'audit log is append-only'); END;

CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON audit
BEGIN SELECT RAISE(ABORT, 'audit log is append-only'); END;
"""


def default_db_path() -> str:
    return os.environ.get(DB_PATH_ENV, DEFAULT_DB_PATH)


@contextmanager
def connect(path: str) -> Iterator[sqlite3.Connection]:
    """Open a connection in autocommit mode; callers use explicit BEGIN IMMEDIATE."""
    if path != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, isolation_level=None, timeout=30)
    try:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=30000")
        yield conn
    finally:
        conn.close()


def init_db(path: str) -> None:
    with connect(path) as conn:
        conn.executescript(SCHEMA)
