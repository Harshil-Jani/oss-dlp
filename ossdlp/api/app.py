"""Admin API and dashboard host.

All JSON routes live under /api and need a logged-in session (see auth.py). The built
admin UI (admin/dist) is served at /. Vault ciphertext is never returned; plaintext is
returned only by POST /api/vault/{id}/unlock, once, with Cache-Control: no-store, and
every unlock writes an audit row.
"""

from __future__ import annotations

import contextlib
import csv
import io
import os
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import yaml
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse, PlainTextResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from ossdlp import __version__
from ossdlp.connectors.slack.config import SlackConfig
from ossdlp.store import Store, VaultError
from ossdlp.store.access import EXPORT_COLUMNS as ACCESS_EXPORT_COLUMNS
from ossdlp.store.audit import EXPORT_COLUMNS
from ossdlp.store.db import connect

from . import listing
from .auth import CSRF_COOKIE, CSRF_HEADER, SESSION_COOKIE, AdminAuth

REPO_ROOT = Path(__file__).resolve().parents[2]
# OSSDLP_ADMIN_DIST points at the built UI when the package is not run from the repo
# (the Docker image installs it into site-packages and sets this to /app/admin/dist).
DEFAULT_DIST = Path(os.environ.get("OSSDLP_ADMIN_DIST") or REPO_ROOT / "admin" / "dist")
MANIFEST_PATH = Path(__file__).resolve().parents[1] / "connectors" / "slack" / "manifest.yaml"
ACTOR = "dashboard-admin"
FINDING_ACTIONS = ("remove", "alert")
# The detection audit log shows only these. Older databases may also hold admin_login,
# vault_unlock, restore and vault_purge rows from before the access log existed: they
# stay in the hash chain and are filtered out of every view and export here.
DETECTION_ACTIONS = FINDING_ACTIONS
# The dashboard shows times in India Standard Time; the chart buckets days the same way so
# a bar for "2 Dec" holds exactly the rows the tables show on 2 Dec.
DISPLAY_TZ = "Asia/Kolkata"
REASON_MIN = 10
# First line of every CSV export from `ossdlp demo`, so fake numbers never end up in an
# audit pack by mistake.
DEMO_CSV_LINE = "# DEMO DATA\n"

AUDIT_COLUMNS = (
    "id", "ts", "tool", "workspace", "channel", "user", "entity_type", "action", "result",
    "masked_snippet", "fingerprint", "detail", "schema_version",
)  # fmt: skip
AUDIT_FILTERS = {
    "id": "id",
    "entity_type": "entity_type",
    "channel": "channel",
    "action": "action",
    "result": "result",
    "user": "user",
    "tool": "tool",
    "workspace": "workspace",
}
AUDIT_SORTABLE = {"id", "ts", "entity_type", "channel", "action", "result", "user"}
ACCESS_COLUMNS = (
    "id", "ts", "tool", "actor", "action", "result", "target", "reason", "detail",
    "schema_version",
)  # fmt: skip
ACCESS_FILTERS = {"id": "id", "action": "action", "result": "result", "actor": "actor",
                  "tool": "tool", "target": "target"}  # fmt: skip
ACCESS_SORTABLE = {"id", "ts", "action", "result", "actor"}
VAULT_COLUMNS = (
    "id", "created_at", "expires_at", "tool", "workspace", "channel", "message_ts", "user",
)  # fmt: skip
VAULT_FILTERS = {"id": "id", "channel": "channel", "user": "user", "tool": "tool"}
VAULT_SORTABLE = {"created_at", "expires_at", "channel", "user"}

SLACK_CAPABILITIES = {
    "detect": "socket",
    "act": "delete_repost",
    "restore": "notify_author",
    "where": [
        "Public channels the bot is in",
        "Private channels the bot is in",
        "DMs and group DMs of the admin who installed the app",
    ],
    "not_covered": [
        "DMs the admin is not in",
        "Deleting other people's DMs (alert only)",
        "Files, attachments, canvases",
        "Messages from before it started",
    ],
}


TELEGRAM_CAPABILITIES = {
    "detect": "long_polling",
    "act": "delete_notice",
    "restore": "none",
    "where": [
        "Groups and supergroups where the bot is an admin",
        "New messages, edits, captions on media, forum topics",
    ],
    "not_covered": [
        "Needs the admin right Delete messages",
        "Messages older than 48 hours cannot be deleted by bots",
        "Other people's private chats (bots only see their own)",
        "Rotate steps by DM only if the author has started the bot",
        "Restore from the vault (unlock works)",
    ],
}


class ReasonBody(BaseModel):
    # 10 characters: enough to name a ticket or incident, so the access log says why.
    reason: str = Field(min_length=REASON_MIN, max_length=500)


class LoginBody(BaseModel):
    password: str = Field(min_length=1, max_length=200)


@dataclass
class ApiDeps:
    store: Store
    auth: AdminAuth
    config_path: str | None = None
    dist_dir: Path | None = DEFAULT_DIST
    # Returns Slack connection facts. Injected in tests; real one calls auth.test.
    slack_status: Callable[[], dict[str, Any]] | None = None
    # (vault_id, actor, reason) -> (action, reason). Real one DMs the author via the bot.
    restore: Callable[[str, str, str], tuple[str, str]] | None = None
    allowed_hosts: list[str] = field(default_factory=lambda: ["127.0.0.1", "localhost"])
    # Id -> display name lookups (SlackNames). None: built from env tokens.
    names: Any = None
    # Telegram bot facts (getMe). Injected in tests; real one reads TELEGRAM_BOT_TOKEN.
    telegram_status: Callable[[], dict[str, Any]] | None = None
    # `ossdlp demo`: fake data, no password (the CLI only allows localhost).
    demo: bool = False
    # Optional support link shown in the sidebar ("Help on WhatsApp"). Hidden when unset.
    help_url: str | None = field(default_factory=lambda: os.environ.get("OSSDLP_HELP_URL") or None)


def _real_slack_status() -> Callable[[], dict[str, Any]]:
    cache: dict[str, Any] = {}

    def status() -> dict[str, Any]:
        if cache and time.monotonic() - cache["at"] < 60:
            return cache["value"]
        from slack_sdk import WebClient
        from slack_sdk.errors import SlackApiError

        out: dict[str, Any] = {"connected": False}
        for key, env in (("bot", "SLACK_BOT_TOKEN"), ("admin", "SLACK_ADMIN_USER_TOKEN")):
            token = os.environ.get(env)
            if not token:
                out[key] = {"ok": False, "error": f"{env} not set"}
                continue
            try:
                r = WebClient(token=token, timeout=5).auth_test()
                out[key] = {
                    "ok": True,
                    "user_id": r.get("user_id"),
                    "team_id": r.get("team_id"),
                    "team": r.get("team"),
                    "granted_scopes": sorted(
                        s for s in (r.headers.get("x-oauth-scopes") or "").split(",") if s
                    ),
                }
            except SlackApiError as e:
                out[key] = {"ok": False, "error": str(e.response.get("error"))}
            except Exception as e:  # network
                out[key] = {"ok": False, "error": type(e).__name__}
        out["connected"] = bool(out["bot"].get("ok") and out["admin"].get("ok"))
        cache.update(at=time.monotonic(), value=out)
        return out

    return status


def _real_restore(config_path: str | None, store: Store) -> Callable[[str, str, str], tuple]:
    def restore(vault_id: str, actor: str, reason: str) -> tuple[str, str]:
        from slack_sdk import WebClient

        from ossdlp.connectors.slack import SlackGuard, SlackWebClient

        token = os.environ.get("SLACK_BOT_TOKEN")
        if not token:
            raise HTTPException(503, "SLACK_BOT_TOKEN is not set on the server")
        config = SlackConfig.load(config_path)
        guard = SlackGuard(config, store, SlackWebClient(bot=WebClient(token=token), admin=None))
        r = guard.restore(vault_id, actor, reason)
        return r.action, r.reason

    return restore


def _real_telegram_status() -> Callable[[], dict[str, Any]]:
    cache: dict[str, Any] = {}

    def status() -> dict[str, Any]:
        if cache and time.monotonic() - cache["at"] < 60:
            return cache["value"]
        from ossdlp.connectors.telegram.client import HttpBotApi, TelegramError

        token = os.environ.get("TELEGRAM_BOT_TOKEN")
        if not token:
            out: dict[str, Any] = {"connected": False, "error": "TELEGRAM_BOT_TOKEN not set"}
        else:
            try:
                me = HttpBotApi(token, timeout=5).get_me()
                out = {"connected": True, "username": me.get("username"), "id": me.get("id")}
            except TelegramError as e:
                out = {"connected": False, "error": e.short}
        cache.update(at=time.monotonic(), value=out)
        return out

    return status


def _real_names(store: Store) -> Any:
    from slack_sdk import WebClient

    from ossdlp.connectors.slack.names import SlackNames
    from ossdlp.store.names import NameCache

    bot = os.environ.get("SLACK_BOT_TOKEN")
    admin = os.environ.get("SLACK_ADMIN_USER_TOKEN")
    return SlackNames(
        NameCache(store.audit.db_path),
        WebClient(token=bot, timeout=5) if bot else None,
        WebClient(token=admin, timeout=5) if admin else None,
    )


def _manifest() -> dict[str, Any]:
    try:
        return yaml.safe_load(MANIFEST_PATH.read_text()) or {}
    except OSError:
        return {}


def create_app(deps: ApiDeps) -> FastAPI:
    app = FastAPI(title="OSS-DLP admin", docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=deps.allowed_hosts)
    store, auth = deps.store, deps.auth
    slack_status = deps.slack_status or _real_slack_status()
    restore_fn = deps.restore or _real_restore(deps.config_path, store)
    names = deps.names if deps.names is not None else _real_names(store)
    telegram_status = deps.telegram_status or _real_telegram_status()
    from ossdlp.store.names import NameCache

    name_cache = NameCache(store.audit.db_path)

    def annotate(rows: list[dict]) -> list[dict]:
        with contextlib.suppress(Exception):  # names are display only; never break a page
            names.annotate(rows)
        # Other connectors (Telegram) write their names straight into the cache.
        with contextlib.suppress(Exception):
            keys = ("user", "channel", "workspace")
            missing = {str(r[k]) for r in rows for k in keys if r.get(k) and not r.get(f"{k}_name")}
            found = name_cache.get(sorted(missing))
            for r in rows:
                for k in keys:
                    if not r.get(f"{k}_name") and str(r.get(k)) in found:
                        r[f"{k}_name"] = found[str(r.get(k))]
        return rows

    def name_ids(filters: dict) -> dict[str, list[str]]:
        q = filters.get("q")
        if not isinstance(q, str) or not q.strip():
            return {}
        ids = name_cache.ids_matching(q.strip())
        return {"user": ids, "channel": ids, "workspace": ids}

    @app.middleware("http")
    async def security_headers(request: Request, call_next):  # noqa: ANN001
        resp = await call_next(request)
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Referrer-Policy", "no-referrer")
        resp.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
            "font-src 'self' data:; connect-src 'self'; frame-ancestors 'none'",
        )
        if request.url.path.startswith("/api"):
            resp.headers.setdefault("Cache-Control", "no-store")
        return resp

    def require_session(request: Request) -> None:
        if deps.demo:
            return
        session = auth.get(request.cookies.get(SESSION_COOKIE))
        if session is None:
            raise HTTPException(401, "not logged in")
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            sent = request.headers.get(CSRF_HEADER, "")
            if not sent or sent != session.csrf:
                raise HTTPException(403, "missing or wrong CSRF token")

    authed = [Depends(require_session)]

    # Auth ----------------------------------------------------------------

    @app.post("/api/auth/login")
    def login(body: LoginBody, request: Request, response: Response) -> dict[str, str]:
        client = request.client.host if request.client else "unknown"
        if auth.throttled(client):
            raise HTTPException(429, "too many failed logins, try again in 15 minutes")
        if not auth.check_password(client, body.password):
            store.access.record(action="admin_login", result="failed", actor=client)
            if auth.throttled(client):
                store.access.record(
                    action="admin_lockout",
                    result="locked",
                    actor=client,
                    detail=f"{auth.failures(client)} failed logins in 15 minutes",
                )
            raise HTTPException(401, "wrong password")
        sid, csrf = auth.create_session()
        secure = request.url.scheme == "https"
        response.set_cookie(
            SESSION_COOKIE, sid, httponly=True, samesite="strict", secure=secure, path="/"
        )
        response.set_cookie(
            CSRF_COOKIE, csrf, httponly=False, samesite="strict", secure=secure, path="/"
        )
        return {"id": "admin", "fullName": "Admin", "csrf": csrf}

    @app.post("/api/auth/logout", dependencies=authed)
    def logout(request: Request, response: Response) -> dict[str, bool]:
        auth.end(request.cookies.get(SESSION_COOKIE))
        response.delete_cookie(SESSION_COOKIE, path="/")
        response.delete_cookie(CSRF_COOKIE, path="/")
        return {"ok": True}

    @app.get("/api/auth/me", dependencies=authed)
    def me() -> dict[str, Any]:
        return {
            "id": "admin",
            "fullName": "Admin",
            "demo": deps.demo,
            "version": __version__,
            "help_url": deps.help_url,
        }

    # Audit and findings --------------------------------------------------

    def _detections_where(filters: dict, search: tuple[str, ...]) -> tuple[str, list]:
        clause, params = listing.where(
            filters,
            exact=AUDIT_FILTERS,
            search=search,
            date_column="ts",
            q_ids=name_ids(filters),
        )
        marks = ", ".join("?" * len(DETECTION_ACTIONS))
        clause = (clause + " AND " if clause else " WHERE ") + f"action IN ({marks})"
        return clause, [*params, *DETECTION_ACTIONS]

    def _audit_list(resource: str, q: listing.ListQuery) -> JSONResponse:
        clause, params = _detections_where(
            q.filters, ("masked_snippet", "detail", "channel", "user", "entity_type")
        )
        cols = ", ".join(AUDIT_COLUMNS)
        with connect(store.audit.db_path) as conn:
            total = conn.execute(f"SELECT COUNT(*) FROM audit{clause}", params).fetchone()[0]  # noqa: S608
            rows = conn.execute(
                f"SELECT {cols} FROM audit{clause} ORDER BY {q.sort_field} {q.sort_order}, id "  # noqa: S608
                f"{q.sort_order} LIMIT ? OFFSET ?",
                [*params, q.limit, q.start],
            ).fetchall()
        data = annotate([dict(r) for r in rows])
        return JSONResponse(data, headers=listing.content_range(resource, q, len(data), total))

    def _list_params(request: Request) -> tuple[str | None, str | None, str | None]:
        p = request.query_params
        return p.get("sort"), p.get("range"), p.get("filter")

    @app.get("/api/audit", dependencies=authed)
    def audit_list(request: Request) -> JSONResponse:
        q = listing.parse(
            *_list_params(request), sortable=AUDIT_SORTABLE, default_sort=("id", "DESC")
        )
        return _audit_list("audit", q)

    @app.get("/api/findings", dependencies=authed)
    def findings_list(request: Request) -> JSONResponse:
        q = listing.parse(
            *_list_params(request), sortable=AUDIT_SORTABLE, default_sort=("id", "DESC")
        )
        return _audit_list("findings", q)

    @app.get("/api/audit/verify", dependencies=authed)
    def audit_verify() -> dict[str, Any]:
        s = store.audit.verify_chain()
        return {"ok": s.ok, "rows": s.rows, "first_bad_id": s.first_bad_id}

    @app.get("/api/audit/export.csv", dependencies=authed)
    def audit_export(request: Request) -> StreamingResponse:
        f = listing._json(request.query_params.get("filter"), {}, "filter")
        if not isinstance(f, dict):
            raise HTTPException(400, "filter must be an object")
        clause, params = _detections_where(dict(f), ("masked_snippet", "detail"))
        cols = ", ".join(EXPORT_COLUMNS)

        def rows() -> Iterator[str]:
            buf = io.StringIO()
            if deps.demo:
                buf.write(DEMO_CSV_LINE)
            w = csv.writer(buf)
            w.writerow(EXPORT_COLUMNS)
            with connect(store.audit.db_path) as conn:
                for r in conn.execute(f"SELECT {cols} FROM audit{clause} ORDER BY id", params):  # noqa: S608
                    w.writerow(list(r))
                    if buf.tell() > 64_000:
                        yield buf.getvalue()
                        buf.seek(0)
                        buf.truncate()
            yield buf.getvalue()

        return StreamingResponse(
            rows(),
            media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="ossdlp-audit.csv"'},
        )

    def _facets(filters: dict) -> dict[str, dict[str, int]]:
        """Counts per entity type and per tool for the type chips. Each facet honours every
        other active filter but not its own, so the chips show what clicking them gives."""
        out: dict[str, dict[str, int]] = {}
        for key, col in (("entity_type", "entity_type"), ("tool", "tool")):
            others = {k: v for k, v in filters.items() if k != key}
            clause, params = _detections_where(
                others, ("masked_snippet", "detail", "channel", "user", "entity_type")
            )
            with connect(store.audit.db_path) as conn:
                rows = conn.execute(
                    f"SELECT {col} k, COUNT(*) n FROM audit{clause} GROUP BY {col} "  # noqa: S608
                    "ORDER BY n DESC, k",
                    params,
                ).fetchall()
            out[key] = {str(r["k"] or "unknown"): int(r["n"]) for r in rows}
        return out

    def _facet_filters(request: Request) -> dict:
        f = listing._json(request.query_params.get("filter"), {}, "filter")
        if not isinstance(f, dict):
            raise HTTPException(400, "filter must be an object")
        return dict(f)

    # Registered before /{row_id} so "facets" is not read as a row id.
    @app.get("/api/findings/facets", dependencies=authed)
    def findings_facets(request: Request) -> dict[str, dict[str, int]]:
        return _facets(_facet_filters(request))

    @app.get("/api/audit/facets", dependencies=authed)
    def audit_facets(request: Request) -> dict[str, dict[str, int]]:
        return _facets(_facet_filters(request))

    def _audit_one(row_id: int) -> dict[str, Any]:
        cols = ", ".join(AUDIT_COLUMNS)
        with connect(store.audit.db_path) as conn:
            r = conn.execute(f"SELECT {cols} FROM audit WHERE id = ?", (row_id,)).fetchone()  # noqa: S608
        if r is None or r["action"] not in DETECTION_ACTIONS:
            raise HTTPException(404, "not found")
        return annotate([dict(r)])[0]

    @app.get("/api/audit/{row_id}", dependencies=authed)
    def audit_one(row_id: int) -> dict[str, Any]:
        return _audit_one(row_id)

    @app.get("/api/findings/{row_id}", dependencies=authed)
    def finding_one(row_id: int) -> dict[str, Any]:
        return _audit_one(row_id)

    # Access log ----------------------------------------------------------

    def _access_where(filters: dict) -> tuple[str, list]:
        return listing.where(
            filters,
            exact=ACCESS_FILTERS,
            search=("actor", "target", "reason", "detail"),
            date_column="ts",
        )

    @app.get("/api/access", dependencies=authed)
    def access_list(request: Request) -> JSONResponse:
        q = listing.parse(
            *_list_params(request), sortable=ACCESS_SORTABLE, default_sort=("id", "DESC")
        )
        clause, params = _access_where(q.filters)
        cols = ", ".join(ACCESS_COLUMNS)
        with connect(store.access.db_path) as conn:
            total = conn.execute(f"SELECT COUNT(*) FROM access_log{clause}", params).fetchone()[0]  # noqa: S608
            rows = conn.execute(
                f"SELECT {cols} FROM access_log{clause} ORDER BY {q.sort_field} {q.sort_order}, "  # noqa: S608
                f"id {q.sort_order} LIMIT ? OFFSET ?",
                [*params, q.limit, q.start],
            ).fetchall()
        data = [dict(r) for r in rows]
        return JSONResponse(data, headers=listing.content_range("access", q, len(data), total))

    @app.get("/api/access/verify", dependencies=authed)
    def access_verify() -> dict[str, Any]:
        st = store.access.verify_chain()
        return {"ok": st.ok, "rows": st.rows, "first_bad_id": st.first_bad_id}

    @app.get("/api/access/export.csv", dependencies=authed)
    def access_export(request: Request) -> StreamingResponse:
        f = listing._json(request.query_params.get("filter"), {}, "filter")
        if not isinstance(f, dict):
            raise HTTPException(400, "filter must be an object")
        clause, params = _access_where(f)
        cols = ", ".join(ACCESS_EXPORT_COLUMNS)

        def rows() -> Iterator[str]:
            buf = io.StringIO()
            if deps.demo:
                buf.write(DEMO_CSV_LINE)
            w = csv.writer(buf)
            w.writerow(ACCESS_EXPORT_COLUMNS)
            with connect(store.access.db_path) as conn:
                for r in conn.execute(f"SELECT {cols} FROM access_log{clause} ORDER BY id", params):  # noqa: S608
                    w.writerow(list(r))
            yield buf.getvalue()

        return StreamingResponse(
            rows(),
            media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="ossdlp-access-log.csv"'},
        )

    @app.get("/api/access/{row_id}", dependencies=authed)
    def access_one(row_id: int) -> dict[str, Any]:
        cols = ", ".join(ACCESS_COLUMNS)
        with connect(store.access.db_path) as conn:
            r = conn.execute(f"SELECT {cols} FROM access_log WHERE id = ?", (row_id,)).fetchone()  # noqa: S608
        if r is None:
            raise HTTPException(404, "not found")
        return dict(r)

    # Vault ---------------------------------------------------------------

    def _vault_rows(conn, clause: str, params: list, tail: str = "", tail_params=()) -> list[dict]:  # noqa: ANN001
        cols = ", ".join(VAULT_COLUMNS)
        rows = conn.execute(f"SELECT {cols} FROM vault{clause}{tail}", [*params, *tail_params])  # noqa: S608
        out = []
        for r in rows.fetchall():
            d = dict(r)
            types = conn.execute(
                "SELECT DISTINCT entity_type FROM audit WHERE detail LIKE ? ORDER BY entity_type",
                (f"vault:{d['id']}%",),
            ).fetchall()
            d["entity_types"] = [t[0] for t in types if t[0]]
            out.append(d)
        return out

    @app.get("/api/vault", dependencies=authed)
    def vault_list(request: Request) -> JSONResponse:
        q = listing.parse(
            *_list_params(request), sortable=VAULT_SORTABLE, default_sort=("created_at", "DESC")
        )
        clause, params = listing.where(
            q.filters, exact=VAULT_FILTERS, search=("channel", "user"), date_column="created_at"
        )
        with connect(store.vault.db_path) as conn:
            total = conn.execute(f"SELECT COUNT(*) FROM vault{clause}", params).fetchone()[0]  # noqa: S608

            data = _vault_rows(
                conn,
                clause,
                params,
                f" ORDER BY {q.sort_field} {q.sort_order} LIMIT ? OFFSET ?",
                (q.limit, q.start),
            )
        data = annotate(data)
        return JSONResponse(data, headers=listing.content_range("vault", q, len(data), total))

    @app.get("/api/vault/{entry_id}", dependencies=authed)
    def vault_one(entry_id: str) -> dict[str, Any]:
        with connect(store.vault.db_path) as conn:
            rows = _vault_rows(conn, " WHERE id = ?", [entry_id])
        if not rows:
            raise HTTPException(404, "not found")
        return annotate(rows)[0]

    @app.post("/api/vault/{entry_id}/unlock", dependencies=authed)
    def vault_unlock(entry_id: str, body: ReasonBody) -> JSONResponse:
        try:
            entry = store.vault.unlock(entry_id, ACTOR, body.reason, tool="admin")
        except VaultError as e:
            raise HTTPException(404 if "not_found" in str(e) else 409, str(e)) from e
        return JSONResponse(
            {
                "id": entry.id,
                "text": entry.text,
                "channel": entry.channel,
                "user": entry.user,
                "access_id": _last_access_id(entry_id, "vault_unlock"),
            },
            headers={"Cache-Control": "no-store"},
        )

    def _last_access_id(entry_id: str, action: str) -> int | None:
        """Id of the access-log row the unlock or restore just wrote (the UI links to it)."""
        with connect(store.access.db_path) as conn:
            r = conn.execute(
                "SELECT id FROM access_log WHERE action = ? AND actor = ? AND target LIKE ? "
                "ORDER BY id DESC LIMIT 1",
                (action, ACTOR, f"%{entry_id}"),
            ).fetchone()
        return int(r[0]) if r else None

    @app.post("/api/vault/{entry_id}/restore", dependencies=authed)
    def vault_restore(entry_id: str, body: ReasonBody) -> dict[str, Any]:
        with connect(store.vault.db_path) as conn:
            row = conn.execute("SELECT tool FROM vault WHERE id = ?", (entry_id,)).fetchone()
        if row is not None and row["tool"] != "slack":
            raise HTTPException(409, f"restore is not available for {row['tool']} yet; use unlock")
        try:
            action, reason = restore_fn(entry_id, ACTOR, body.reason)
        except VaultError as e:
            raise HTTPException(404 if "not_found" in str(e) else 409, str(e)) from e
        if action != "restored":
            raise HTTPException(502, f"restore failed: {reason}")
        return {
            "result": action,
            "detail": reason,
            "access_id": _last_access_id(entry_id, "restore"),
        }

    # Connectors, config, stats ------------------------------------------

    def _user_names(st: dict[str, Any]) -> dict[str, Any]:
        ids = [
            x
            for x in ((st.get("bot") or {}).get("user_id"), (st.get("admin") or {}).get("user_id"))
            if x
        ]
        try:
            found = names.users(ids)
        except Exception:
            found = {}
        return {
            "bot_user_name": found.get((st.get("bot") or {}).get("user_id") or ""),
            "admin_user_name": found.get((st.get("admin") or {}).get("user_id") or ""),
        }

    def _slack_connector() -> dict[str, Any]:
        m = _manifest()
        scopes = (m.get("oauth_config") or {}).get("scopes") or {}
        events = (m.get("settings") or {}).get("event_subscriptions") or {}
        st = slack_status()
        return {
            "id": "slack",
            "name": "Slack",
            "connected": bool(st.get("connected")),
            "demo": bool(st.get("demo")),
            "bot_user_id": (st.get("bot") or {}).get("user_id"),
            "admin_user_id": (st.get("admin") or {}).get("user_id"),
            **_user_names(st),
            "team": (st.get("bot") or {}).get("team"),
            "team_id": (st.get("bot") or {}).get("team_id"),
            "errors": [
                f"{k}: {v.get('error')}"
                for k, v in st.items()
                if isinstance(v, dict) and not v.get("ok") and v.get("error")
            ],
            "granted_scopes": {
                "bot": (st.get("bot") or {}).get("granted_scopes", []),
                "user": (st.get("admin") or {}).get("granted_scopes", []),
            },
            "manifest_scopes": {"bot": scopes.get("bot", []), "user": scopes.get("user", [])},
            "events": {
                "bot": events.get("bot_events", []),
                "user": events.get("user_events", []),
            },
            "socket_mode": bool((m.get("settings") or {}).get("socket_mode_enabled")),
            "capabilities": SLACK_CAPABILITIES,
        }

    def _telegram_connector() -> dict[str, Any]:
        st = telegram_status()
        with connect(store.audit.db_path) as conn:
            chat_ids = [
                r[0]
                for r in conn.execute(
                    "SELECT DISTINCT workspace FROM audit "
                    "WHERE tool = 'telegram' AND workspace IS NOT NULL"
                )
            ]
        titles = name_cache.get(chat_ids)
        return {
            "id": "telegram",
            "name": "Telegram",
            "connected": bool(st.get("connected")),
            "demo": bool(st.get("demo")),
            "bot_username": st.get("username"),
            "errors": [st["error"]] if st.get("error") else [],
            "chats_seen": [{"id": c, "title": titles.get(c)} for c in chat_ids],
            "capabilities": TELEGRAM_CAPABILITIES,
        }

    def _activity() -> dict[str, dict[str, Any]]:
        """Newest detection and finding count per tool. Not a heartbeat: a quiet but healthy
        connector has an old last_event_at; liveness is the `connected` status check."""
        marks = ", ".join("?" * len(FINDING_ACTIONS))
        with connect(store.audit.db_path) as conn:
            rows = conn.execute(
                f"SELECT tool, MAX(ts) last, COUNT(*) n FROM audit WHERE action IN ({marks}) "  # noqa: S608
                "GROUP BY tool",
                FINDING_ACTIONS,
            ).fetchall()
        return {
            str(r["tool"]): {"last_event_at": r["last"], "findings_count": r["n"]} for r in rows
        }

    def _modes() -> dict[str, str | None]:
        """Default mode per connector from ossdlp.yaml (auto | alert | off). None when the
        config cannot be read, so the UI shows nothing rather than a guess."""
        out: dict[str, str | None] = {"slack": None, "telegram": None}
        with contextlib.suppress(Exception):
            out["slack"] = SlackConfig.load(deps.config_path).mode.value
        with contextlib.suppress(Exception):
            from ossdlp.connectors.telegram import TelegramConfig

            out["telegram"] = TelegramConfig.load(deps.config_path).mode.value
        return out

    def _connectors() -> list[dict[str, Any]]:
        act = _activity()
        modes = _modes()
        out = []
        for c in (_slack_connector(), _telegram_connector()):
            a = act.get(c["id"], {})
            c["last_event_at"] = a.get("last_event_at")
            c["findings_count"] = a.get("findings_count", 0)
            c["mode"] = modes.get(c["id"])
            out.append(c)
        return out

    @app.get("/api/connectors", dependencies=authed)
    def connectors_list() -> JSONResponse:
        data = _connectors()
        n = len(data)
        return JSONResponse(
            data, headers={"Content-Range": f"connectors 0-{n - 1}/{n}", "X-Total-Count": str(n)}
        )

    @app.get("/api/connectors/{cid}", dependencies=authed)
    def connector_one(cid: str) -> dict[str, Any]:
        for c in _connectors():
            if c["id"] == cid:
                return c
        raise HTTPException(404, "not found")

    @app.get("/api/config", dependencies=authed)
    def config_view() -> dict[str, Any]:
        c = SlackConfig.load(deps.config_path)
        return {
            "id": "slack",
            "mode": c.mode.value,
            "dms": c.dms.value,
            "admin_channel": c.admin_channel,
            "vault_expiry_days": c.vault_expiry_days,
            "restore": c.restore,
            "channels": [{"channel": k, "mode": v.value} for k, v in sorted(c.channels.items())],
            "editable": False,
        }

    @app.get("/api/stats", dependencies=authed)
    def stats(days: int = 14) -> dict[str, Any]:
        """Overview numbers for the last ``days`` days (IST calendar days, today included),
        plus the same numbers for the period of equal length just before it."""
        from datetime import datetime, timedelta

        days = max(1, min(days, 90))
        tz = ZoneInfo(DISPLAY_TZ)
        today = datetime.now(tz).date()
        start_day = today - timedelta(days=days - 1)
        prev_start_day = start_day - timedelta(days=days)
        start = datetime.combine(start_day, datetime.min.time(), tz)
        prev_start = datetime.combine(prev_start_day, datetime.min.time(), tz)
        marks = ", ".join("?" * len(FINDING_ACTIONS))
        # Stored ts are UTC ISO strings; compare against UTC bounds, bucket in Python.
        bound = prev_start.astimezone(ZoneInfo("UTC")).isoformat(timespec="microseconds")
        with connect(store.audit.db_path) as conn:
            rows = conn.execute(
                f"SELECT ts, tool, entity_type, action, result FROM audit "  # noqa: S608
                f"WHERE action IN ({marks}) AND ts >= ?",
                [*FINDING_ACTIONS, bound],
            ).fetchall()
            latest = conn.execute(
                f"SELECT id, ts, tool, channel, user, entity_type, action, result, "  # noqa: S608
                f"masked_snippet FROM audit WHERE action IN ({marks}) ORDER BY id DESC LIMIT 8",
                FINDING_ACTIONS,
            ).fetchall()
            vault_count = conn.execute("SELECT COUNT(*) FROM vault").fetchone()[0]

        def kind(action: str, result: str) -> str:
            if result != "ok":
                return "failed"
            return "removed" if action == "remove" else "alerted"

        def empty() -> dict[str, int]:
            return {"findings": 0, "removed": 0, "alerted": 0, "failed": 0}

        series = {
            (start_day + timedelta(days=i)).isoformat(): {
                "removed": 0, "alerted": 0, "failed": 0, "slack": 0, "telegram": 0, "other": 0,
            }
            for i in range(days)
        }  # fmt: skip
        period, previous = empty(), empty()
        by_tool: dict[str, dict[str, Any]] = {}
        by_entity: dict[str, int] = {}
        for r in rows:
            try:
                local = datetime.fromisoformat(r["ts"]).astimezone(tz)
            except (TypeError, ValueError):
                continue
            k = kind(r["action"], r["result"])
            if local < start:
                previous["findings"] += 1
                previous[k] += 1
                continue
            period["findings"] += 1
            period[k] += 1
            tool = str(r["tool"] or "other")
            t = by_tool.setdefault(
                tool, {"tool": tool, "count": 0, "removed": 0, "alerted": 0, "failed": 0}
            )
            t["count"] += 1
            t[k] += 1
            ent = r["entity_type"] or "unknown"
            by_entity[ent] = by_entity.get(ent, 0) + 1
            day = series.get(local.date().isoformat())
            if day is not None:
                # removed/alerted keep their old meaning (action), failed is counted apart
                day["removed" if r["action"] == "remove" else "alerted"] += 1
                if k == "failed":
                    day["failed"] += 1
                day[tool if tool in ("slack", "telegram") else "other"] += 1
        chain = store.audit.verify_chain()
        return {
            "days": days,
            "tz": DISPLAY_TZ,
            "since": start_day.isoformat(),
            "totals": {**period, "vault_entries": vault_count},
            "previous": previous,
            "by_tool": sorted(by_tool.values(), key=lambda t: (-t["count"], t["tool"])),
            "by_entity_type": [
                {"entity_type": e, "count": n}
                for e, n in sorted(by_entity.items(), key=lambda x: (-x[1], x[0]))
            ],
            "by_day": [{"day": d, **v} for d, v in series.items()],
            "latest": annotate([dict(r) for r in latest]),
            "chain": {
                "ok": chain.ok,
                "rows": chain.rows,
                "first_bad_id": chain.first_bad_id,
                "checked_at": datetime.now(ZoneInfo("UTC")).isoformat(timespec="seconds"),
            },
        }

    @app.get("/api/health")
    def health() -> dict[str, object]:
        """No login needed: container health checks and uptime monitors. ``demo`` tells the
        UI to show the "Demo data" banner."""
        return {"ok": True, "version": __version__, "demo": deps.demo}

    @app.get("/healthz")
    def healthz() -> dict[str, bool]:
        return {"ok": True}

    @app.api_route("/api/{rest:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
    def api_not_found(rest: str) -> None:
        raise HTTPException(404, "not found")

    dist = deps.dist_dir
    if dist and (dist / "index.html").exists():
        app.mount("/", StaticFiles(directory=dist, html=True), name="admin")
    else:

        @app.get("/")
        def no_ui() -> PlainTextResponse:
            return PlainTextResponse(
                "The admin UI is not built. Run: cd admin && npm ci && npm run build", 503
            )

    return app
