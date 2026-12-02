"""Cache of display names for ids. Display only: the audit log keeps the raw ids."""

from __future__ import annotations

from datetime import datetime, timedelta

from .audit import utcnow
from .db import connect, init_db

REFRESH_AFTER = timedelta(hours=24)


class NameCache:
    def __init__(self, db_path: str):
        self.db_path = db_path
        init_db(db_path)

    def get(self, ids: list[str], *, now: datetime | None = None) -> dict[str, str]:
        """Fresh (under 24h) names for the given ids."""
        if not ids:
            return {}
        cutoff = ((now or utcnow()) - REFRESH_AFTER).isoformat()
        marks = ", ".join("?" * len(ids))
        with connect(self.db_path) as conn:
            rows = conn.execute(
                f"SELECT id, name FROM names WHERE id IN ({marks}) AND fetched_at >= ?",  # noqa: S608
                [*ids, cutoff],
            ).fetchall()
        return {r["id"]: r["name"] for r in rows}

    def put(self, id_: str, kind: str, name: str, *, now: datetime | None = None) -> None:
        with connect(self.db_path) as conn:
            conn.execute(
                "INSERT INTO names (id, kind, name, fetched_at) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(id) DO UPDATE SET kind=excluded.kind, name=excluded.name, "
                "fetched_at=excluded.fetched_at",
                (id_, kind, name, (now or utcnow()).isoformat()),
            )

    def ids_matching(self, text: str, limit: int = 200) -> list[str]:
        """Ids whose cached name contains ``text`` (for search by name)."""
        with connect(self.db_path) as conn:
            rows = conn.execute(
                "SELECT id FROM names WHERE name LIKE ? LIMIT ?", (f"%{text}%", limit)
            ).fetchall()
        return [r["id"] for r in rows]
