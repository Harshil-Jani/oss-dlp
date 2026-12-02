"""Processed-event ledger, so a restart or a redelivered event never acts twice.

A message is claimed before any action runs, inside one INSERT guarded by two unique
constraints:

- ``(tool, workspace, channel, message_ts, content_digest)``: the same message with the
  same findings. Catches Slack retries, and ``message_changed`` events that do not change
  what was found (link unfurls).
- ``(tool, workspace, source_event_id)``: the Slack ``event_id`` when one is supplied.

``content_digest`` is an HMAC over the findings' fingerprints, so the table holds no
message text and no raw values.

Trade-off: claiming before acting means a crash between the claim and the Slack calls
leaves that message unhandled (at most once). Acting twice would mean a second delete
attempt and a duplicate public notice, which is worse for v0.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta

from .audit import utcnow
from .db import connect, init_db

DEFAULT_RETENTION_DAYS = 30


class EventLedger:
    def __init__(self, db_path: str):
        self.db_path = db_path
        init_db(db_path)

    def claim(
        self,
        *,
        tool: str,
        workspace: str | None,
        channel: str,
        message_ts: str,
        content_digest: str,
        source_event_id: str | None = None,
    ) -> bool:
        """Record the event. True the first time, False if it was already processed."""
        try:
            with connect(self.db_path) as conn:
                conn.execute(
                    "INSERT INTO events (created_at, tool, workspace, source_event_id, channel,"
                    " message_ts, content_digest) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (
                        utcnow().isoformat(),
                        tool,
                        workspace or "",
                        source_event_id,
                        channel,
                        message_ts,
                        content_digest,
                    ),
                )
        except sqlite3.IntegrityError:
            return False
        return True

    def record_posted(self, *, tool: str, workspace: str | None, channel: str, ts: str) -> None:
        """Remember a message the guard posted itself, so its echo is never scanned."""
        with connect(self.db_path) as conn:
            conn.execute(
                "INSERT OR IGNORE INTO posted (tool, workspace, channel, ts, created_at)"
                " VALUES (?, ?, ?, ?, ?)",
                (tool, workspace or "", channel, ts, utcnow().isoformat()),
            )

    def was_posted(self, *, tool: str, workspace: str | None, channel: str, ts: str) -> bool:
        with connect(self.db_path) as conn:
            row = conn.execute(
                "SELECT 1 FROM posted WHERE tool=? AND workspace=? AND channel=? AND ts=?",
                (tool, workspace or "", channel, ts),
            ).fetchone()
        return row is not None

    def prune(self, days: int = DEFAULT_RETENTION_DAYS, *, now: datetime | None = None) -> int:
        cutoff = ((now or utcnow()) - timedelta(days=days)).isoformat()
        with connect(self.db_path) as conn:
            n = conn.execute("DELETE FROM events WHERE created_at < ?", (cutoff,)).rowcount
            n += conn.execute("DELETE FROM posted WHERE created_at < ?", (cutoff,)).rowcount
        return n
