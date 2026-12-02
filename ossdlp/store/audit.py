"""Append-only, hash-chained audit log.

Raw sensitive values never reach this table. Each finding is stored as a masked snippet
plus an HMAC-SHA256 fingerprint keyed with a per-install secret, so the same value can be
matched across rows without being recoverable (a plain hash of a 12-digit ID could be
brute forced in seconds).

Each row stores the hash of the previous row. ``verify_chain`` recomputes the chain and
reports the first row that does not match.
"""

from __future__ import annotations

import csv
import hashlib
import hmac
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TextIO

from .db import connect, init_db

GENESIS_HASH = "0" * 64

FIELDS = (
    "ts",
    "tool",
    "workspace",
    "channel",
    "user",
    "entity_type",
    "action",
    "result",
    "masked_snippet",
    "fingerprint",
    "detail",
)
EXPORT_COLUMNS = ("id", *FIELDS, "prev_hash", "row_hash")


def utcnow() -> datetime:
    return datetime.now(UTC)


def _row_hash(prev_hash: str, values: dict[str, str | None]) -> str:
    canonical = json.dumps([prev_hash, [values[f] for f in FIELDS]], separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


@dataclass(frozen=True)
class ChainStatus:
    ok: bool
    rows: int
    first_bad_id: int | None = None


class AuditLog:
    def __init__(self, db_path: str, hmac_key: bytes):
        self.db_path = db_path
        self._hmac_key = hmac_key
        init_db(db_path)

    def fingerprint(self, raw_value: str) -> str:
        return hmac.new(self._hmac_key, raw_value.encode(), hashlib.sha256).hexdigest()

    def record(
        self,
        *,
        tool: str,
        action: str,
        result: str,
        workspace: str | None = None,
        channel: str | None = None,
        user: str | None = None,
        entity_type: str | None = None,
        masked_snippet: str | None = None,
        raw_value: str | None = None,
        detail: str | None = None,
    ) -> int:
        """Append one row. ``raw_value`` is fingerprinted here and then dropped."""
        values: dict[str, str | None] = {
            "ts": utcnow().isoformat(timespec="microseconds"),
            "tool": tool,
            "workspace": workspace,
            "channel": channel,
            "user": user,
            "entity_type": entity_type,
            "action": action,
            "result": result,
            "masked_snippet": masked_snippet,
            "fingerprint": self.fingerprint(raw_value) if raw_value is not None else None,
            "detail": detail,
        }
        with connect(self.db_path) as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                last = conn.execute(
                    "SELECT row_hash FROM audit ORDER BY id DESC LIMIT 1"
                ).fetchone()
                prev = last["row_hash"] if last else GENESIS_HASH
                row_hash = _row_hash(prev, values)
                cols = ", ".join((*FIELDS, "prev_hash", "row_hash"))
                marks = ", ".join("?" * (len(FIELDS) + 2))
                cur = conn.execute(
                    f"INSERT INTO audit ({cols}) VALUES ({marks})",  # noqa: S608 (fixed columns)
                    (*[values[f] for f in FIELDS], prev, row_hash),
                )
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                raise
        return int(cur.lastrowid or 0)

    def rows(self) -> list[dict[str, object]]:
        with connect(self.db_path) as conn:
            return [dict(r) for r in conn.execute("SELECT * FROM audit ORDER BY id")]

    def verify_chain(self) -> ChainStatus:
        prev = GENESIS_HASH
        rows = self.rows()
        for r in rows:
            values = {f: r[f] for f in FIELDS}
            if r["prev_hash"] != prev or _row_hash(prev, values) != r["row_hash"]:  # type: ignore[arg-type]
                return ChainStatus(ok=False, rows=len(rows), first_bad_id=int(r["id"]))  # type: ignore[call-overload]
            prev = str(r["row_hash"])
        return ChainStatus(ok=True, rows=len(rows))

    def export_csv(self, out: TextIO) -> int:
        """Write every row as CSV. Returns the number of rows written."""
        writer = csv.writer(out)
        writer.writerow(EXPORT_COLUMNS)
        rows = self.rows()
        for r in rows:
            writer.writerow([r[c] for c in EXPORT_COLUMNS])
        return len(rows)
