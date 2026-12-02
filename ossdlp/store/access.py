"""Access log: who touched removed originals or the admin dashboard.

Kept apart from the detection audit log (audit.py) so each answers one question:
the audit log says what was found and what was done about it; the access log says who
looked at or moved an original, and who failed to get in.

Rows: failed admin logins, lockouts, vault unlocks (allowed or refused), restores, and
vault purges (actor ``system``). Successful logins are not recorded. Append-only (database
triggers) with its own hash chain and ``schema_version``, like the audit log.
"""

from __future__ import annotations

import csv
import hashlib
import json
from typing import TextIO

from .audit import GENESIS_HASH, ChainError, ChainStatus, utcnow
from .db import connect, init_db

SCHEMA_VERSION = 1
FIELDS = ("ts", "tool", "actor", "action", "result", "target", "reason", "detail")
EXPORT_COLUMNS = ("id", *FIELDS, "schema_version", "prev_hash", "row_hash")


def _hash_v1(prev_hash: str, values: dict[str, str | None]) -> str:
    canonical = json.dumps(
        [1, prev_hash, [values[f] for f in FIELDS]], separators=(",", ":"), ensure_ascii=False
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


_HASHERS = {1: _hash_v1}


def row_hash(version: int, prev_hash: str, values: dict[str, str | None]) -> str:
    try:
        return _HASHERS[version](prev_hash, values)
    except KeyError as e:
        raise ChainError(f"unknown access_log schema_version {version}") from e


class AccessLog:
    def __init__(self, db_path: str):
        self.db_path = db_path
        init_db(db_path)

    def record(
        self,
        *,
        action: str,
        result: str,
        tool: str = "admin",
        actor: str | None = None,
        target: str | None = None,
        reason: str | None = None,
        detail: str | None = None,
    ) -> int:
        values: dict[str, str | None] = {
            "ts": utcnow().isoformat(timespec="microseconds"),
            "tool": tool,
            "actor": actor,
            "action": action,
            "result": result,
            "target": target,
            "reason": reason,
            "detail": detail,
        }
        with connect(self.db_path) as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                last = conn.execute(
                    "SELECT row_hash FROM access_log ORDER BY id DESC LIMIT 1"
                ).fetchone()
                prev = last["row_hash"] if last else GENESIS_HASH
                h = row_hash(SCHEMA_VERSION, prev, values)
                cols = ", ".join((*FIELDS, "schema_version", "prev_hash", "row_hash"))
                marks = ", ".join("?" * (len(FIELDS) + 3))
                cur = conn.execute(
                    f"INSERT INTO access_log ({cols}) VALUES ({marks})",  # noqa: S608 (fixed columns)
                    (*[values[f] for f in FIELDS], SCHEMA_VERSION, prev, h),
                )
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                raise
        return int(cur.lastrowid or 0)

    def rows(self) -> list[dict[str, object]]:
        with connect(self.db_path) as conn:
            return [dict(r) for r in conn.execute("SELECT * FROM access_log ORDER BY id")]

    def verify_chain(self) -> ChainStatus:
        prev = GENESIS_HASH
        rows = self.rows()
        for r in rows:
            values = {f: r[f] for f in FIELDS}
            try:
                expected = row_hash(int(r["schema_version"]), prev, values)  # type: ignore[arg-type,call-overload]
            except (ChainError, TypeError, ValueError):
                expected = None
            if r["prev_hash"] != prev or expected != r["row_hash"]:
                return ChainStatus(ok=False, rows=len(rows), first_bad_id=int(r["id"]))  # type: ignore[call-overload]
            prev = str(r["row_hash"])
        return ChainStatus(ok=True, rows=len(rows))

    def export_csv(self, out: TextIO) -> int:
        writer = csv.writer(out)
        writer.writerow(EXPORT_COLUMNS)
        rows = self.rows()
        for r in rows:
            writer.writerow([r[c] for c in EXPORT_COLUMNS])
        return len(rows)
