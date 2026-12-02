"""react-admin "simple REST" list parameters, turned into safe SQL.

    GET /api/audit?sort=["ts","DESC"]&range=[0,24]&filter={"entity_type":"pan"}

Response carries ``Content-Range: audit 0-24/319`` and ``X-Total-Count: 319``.
Column names are never taken from the request: only whitelisted fields are accepted,
and every value is a bound parameter.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date, timedelta

from fastapi import HTTPException

MAX_PAGE = 500


@dataclass
class ListQuery:
    sort_field: str
    sort_order: str
    start: int
    end: int
    filters: dict[str, object] = field(default_factory=dict)

    @property
    def limit(self) -> int:
        return self.end - self.start + 1


def _json(raw: str | None, default: object, name: str) -> object:
    if raw in (None, ""):
        return default
    try:
        return json.loads(raw)
    except json.JSONDecodeError as e:
        raise HTTPException(400, f"{name} is not valid JSON") from e


def parse(
    sort: str | None,
    range_: str | None,
    filter_: str | None,
    *,
    sortable: set[str],
    default_sort: tuple[str, str],
) -> ListQuery:
    s = _json(sort, list(default_sort), "sort")
    r = _json(range_, [0, 24], "range")
    f = _json(filter_, {}, "filter")
    if not (isinstance(s, list) and len(s) == 2 and all(isinstance(x, str) for x in s)):
        raise HTTPException(400, 'sort must look like ["field","ASC"]')
    if not (isinstance(r, list) and len(r) == 2 and all(isinstance(x, int) for x in r)):
        raise HTTPException(400, "range must look like [0,24]")
    if not isinstance(f, dict):
        raise HTTPException(400, "filter must be an object")
    field_, order = s
    if field_ not in sortable:
        field_ = default_sort[0]
    order = "ASC" if order.upper() == "ASC" else "DESC"
    start, end = max(0, r[0]), max(0, r[1])
    if end < start:
        end = start
    end = min(end, start + MAX_PAGE - 1)
    return ListQuery(field_, order, start, end, f)


def date_bound(value: object, *, upper: bool) -> str | None:
    """'2026-12-03' -> ISO bound. Upper bounds include the whole day."""
    if not isinstance(value, str) or not value:
        return None
    try:
        d = date.fromisoformat(value[:10])
    except ValueError as e:
        raise HTTPException(400, f"bad date {value!r}") from e
    return (d + timedelta(days=1)).isoformat() if upper else d.isoformat()


def where(
    filters: dict[str, object],
    *,
    exact: dict[str, str],
    search: tuple[str, ...] = (),
    date_column: str | None = None,
    q_ids: dict[str, list[str]] | None = None,
) -> tuple[str, list[object]]:
    """Build a WHERE clause. ``exact`` maps filter key -> column (whitelist).

    ``q_ids`` (column -> ids whose display name matched the search) widens the ``q``
    search so people can search by name while the table keeps ids.
    """
    clauses: list[str] = []
    params: list[object] = []
    for key, value in filters.items():
        if key in exact:
            col = exact[key]
            if isinstance(value, list):
                if not value:
                    clauses.append("0")
                    continue
                clauses.append(f"{col} IN ({', '.join('?' * len(value))})")
                params.extend(str(v) for v in value)
            elif value not in (None, ""):
                clauses.append(f"{col} = ?")
                params.append(str(value))
        elif key == "q" and search and isinstance(value, str) and value.strip():
            like = f"%{value.strip()}%"
            ors = [f"{c} LIKE ?" for c in search]
            params.extend([like] * len(search))
            for col, ids in (q_ids or {}).items():
                if ids:
                    ors.append(f"{col} IN ({', '.join('?' * len(ids))})")
                    params.extend(ids)
            clauses.append("(" + " OR ".join(ors) + ")")
        elif date_column and key in ("date_gte", "date_lte"):
            bound = date_bound(value, upper=key == "date_lte")
            if bound:
                clauses.append(f"{date_column} {'<' if key == 'date_lte' else '>='} ?")
                params.append(bound)
    return (" WHERE " + " AND ".join(clauses)) if clauses else "", params


def content_range(resource: str, q: ListQuery, returned: int, total: int) -> dict[str, str]:
    last = q.start + returned - 1 if returned else q.start
    return {
        "Content-Range": f"{resource} {q.start}-{last}/{total}",
        "X-Total-Count": str(total),
        "Cache-Control": "no-store",
    }
