"""SQLite access. One short-lived connection per operation, so it is safe to call from
the worker threads that Slack Bolt runs listeners on."""

from __future__ import annotations

import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

DB_PATH_ENV = "MASKLINE_DB_PATH"
DEFAULT_DB_PATH = "data/maskline.db"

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
    prev_hash       TEXT NOT NULL,
    row_hash        TEXT NOT NULL
);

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
