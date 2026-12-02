"""Append-only, hash-chained audit log.

Raw sensitive values never reach this table. Each finding is stored as a masked snippet
plus an HMAC-SHA256 fingerprint keyed with a per-install secret, so the same value can be
matched across rows without being recoverable (a plain hash of a 12-digit ID could be
brute forced in seconds).

Each row stores the hash of the previous row. ``verify_chain`` recomputes the chain and
reports the first row that does not match.

Every row carries a ``schema_version`` that is part of its hashed payload, and the hash
function is chosen per row by that version. A later version can add fields (or move them
into the ``attrs`` JSON column) without breaking verification of older rows.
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
SCHEMA_VERSION = 1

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
EXPORT_COLUMNS = ("id", *FIELDS, "attrs", "schema_version", "prev_hash", "row_hash")


class ChainError(ValueError):
    pass


def utcnow() -> datetime:
    return datetime.now(UTC)


def _hash_v1(prev_hash: str, values: dict[str, str | None], attrs: str | None) -> str:
    canonical = json.dumps(
        [1, prev_hash, [values[f] for f in FIELDS], attrs],
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


# One entry per schema version. Never change an existing entry; add a new version.
_HASHERS = {1: _hash_v1}


def row_hash(version: int, prev_hash: str, values: dict[str, str | None], attrs: str | None) -> str:
    try:
        hasher = _HASHERS[version]
    except KeyError as e:
        raise ChainError(f"unknown audit schema_version {version}") from e
    return hasher(prev_hash, values, attrs)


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
        attrs: dict[str, object] | None = None,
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
        attrs_json = json.dumps(attrs, sort_keys=True, separators=(",", ":")) if attrs else None
        with connect(self.db_path) as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                last = conn.execute(
                    "SELECT row_hash FROM audit ORDER BY id DESC LIMIT 1"
                ).fetchone()
                prev = last["row_hash"] if last else GENESIS_HASH
                h = row_hash(SCHEMA_VERSION, prev, values, attrs_json)
                cols = ", ".join((*FIELDS, "attrs", "schema_version", "prev_hash", "row_hash"))
                marks = ", ".join("?" * (len(FIELDS) + 4))
                cur = conn.execute(
                    f"INSERT INTO audit ({cols}) VALUES ({marks})",  # noqa: S608 (fixed columns)
                    (*[values[f] for f in FIELDS], attrs_json, SCHEMA_VERSION, prev, h),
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
            try:
                expected = row_hash(int(r["schema_version"]), prev, values, r["attrs"])  # type: ignore[arg-type,call-overload]
            except (ChainError, TypeError, ValueError):
                expected = None
            if r["prev_hash"] != prev or expected != r["row_hash"]:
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
