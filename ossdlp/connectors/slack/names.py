"""Turn Slack ids into names for the admin dashboard.

- users: real name, else display name (users.info, bot scope users:read)
- channels: "#name" (conversations.info, bot scopes channels:read / groups:read)
- DMs and group DMs: looked up with the admin USER token, because the bot is not a member
  of the admin's DMs (user scopes im:read / mpim:read). "Your DM (notes to self)" for the
  admin's self-DM, "DM with <name>", "Group DM: a, b, c".
- workspaces: the team name from auth.test.

Names are cached in SQLite for 24 hours. When a lookup fails (for example a scope the
installed app does not have yet) the id is shown instead, and the failure is remembered
for 5 minutes (in memory only) so a page load does not hammer the API.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any, Protocol

from ossdlp.store.names import NameCache

log = logging.getLogger(__name__)
FAILURE_TTL_SECONDS = 300  # failed lookups are retried after 5 minutes, never stored
SELF_DM_LABEL = "Your DM (notes to self)"
DASHBOARD_ADMIN = "dashboard-admin"


class _Client(Protocol):
    def users_info(self, *, user: str) -> Any: ...
    def conversations_info(self, *, channel: str) -> Any: ...
    def conversations_members(self, *, channel: str) -> Any: ...
    def auth_test(self) -> Any: ...


class SlackNames:
    def __init__(self, cache: NameCache, bot: _Client | None, admin: _Client | None):
        self.cache = cache
        self.bot = bot
        self.admin = admin
        self._failed: dict[str, float] = {}
        self._admin_user_id: str | None = None
        self._lock = threading.Lock()

    # Helpers -------------------------------------------------------------

    def _recently_failed(self, key: str) -> bool:
        with self._lock:
            t = self._failed.get(key)
            return t is not None and time.monotonic() - t < FAILURE_TTL_SECONDS

    def _fail(self, key: str, why: object) -> None:
        log.info("name lookup failed for %s: %s", key, why)
        with self._lock:
            self._failed[key] = time.monotonic()

    def _call(self, client: _Client | None, method: str, key: str, **kw: str) -> Any:
        if client is None or self._recently_failed(f"{method}:{key}"):
            return None
        try:
            return getattr(client, method)(**kw)
        except Exception as e:  # SlackApiError (missing_scope, not_in_channel), network
            err = getattr(getattr(e, "response", None), "get", lambda _k: None)("error") or e
            self._fail(f"{method}:{key}", err)
            return None

    def admin_user_id(self) -> str | None:
        if self._admin_user_id is None:
            r = self._call(self.admin, "auth_test", "admin")
            if r is not None:
                self._admin_user_id = r.get("user_id")
        return self._admin_user_id

    # Lookups -------------------------------------------------------------

    def _user_name(self, uid: str) -> str | None:
        r = self._call(self.bot, "users_info", uid, user=uid)
        if r is None:
            return None
        u = r.get("user") or {}
        profile = u.get("profile") or {}
        name = (
            u.get("real_name")
            or profile.get("real_name")
            or profile.get("display_name")
            or u.get("name")
        )
        if name:
            self.cache.put(uid, "user", name)
        return name

    def _conversation_name(self, cid: str) -> str | None:
        info = None
        if not cid.startswith("D"):  # channels and private channels: the bot is a member
            info = self._call(self.bot, "conversations_info", f"bot:{cid}", channel=cid)
        if info is None:  # DMs, group DMs, or channels the bot cannot see
            info = self._call(self.admin, "conversations_info", f"admin:{cid}", channel=cid)
        if info is None:
            return None
        ch = info.get("channel") or {}
        if ch.get("is_im"):
            other = ch.get("user")
            if other and other == self.admin_user_id():
                label = SELF_DM_LABEL
            else:
                label = f"DM with {self.users([other]).get(other, other) if other else 'unknown'}"
        elif ch.get("is_mpim"):
            r = self._call(self.admin, "conversations_members", f"mem:{cid}", channel=cid)
            me = self.admin_user_id()
            members = [m for m in ((r.get("members") if r else None) or []) if m != me]
            if members:
                names = self.users(members)
                label = "Group DM: " + ", ".join(names.get(m, m) for m in members)
            else:
                label = "Group DM"
        elif ch.get("name"):
            label = f"#{ch['name']}"
        else:
            return None
        self.cache.put(cid, "conversation", label)
        return label

    # Public --------------------------------------------------------------

    def users(self, ids: list[str]) -> dict[str, str]:
        wanted = sorted({i for i in ids if i and i.startswith(("U", "W"))})
        out = self.cache.get(wanted)
        for uid in wanted:
            if uid not in out:
                name = self._user_name(uid)
                if name:
                    out[uid] = name
        return out

    def conversations(self, ids: list[str]) -> dict[str, str]:
        wanted = sorted({i for i in ids if i and i[0] in "CGD"})
        out = self.cache.get(wanted)
        for cid in wanted:
            if cid not in out:
                name = self._conversation_name(cid)
                if name:
                    out[cid] = name
        return out

    def workspaces(self, ids: list[str]) -> dict[str, str]:
        wanted = sorted({i for i in ids if i and i.startswith(("T", "E"))})
        out = self.cache.get(wanted)
        missing = [w for w in wanted if w not in out]
        if missing:
            r = self._call(self.bot, "auth_test", "team")
            if r is not None and r.get("team_id") and r.get("team"):
                self.cache.put(r["team_id"], "workspace", r["team"])
                if r["team_id"] in missing:
                    out[r["team_id"]] = r["team"]
        return out

    def annotate(self, rows: list[dict]) -> list[dict]:
        """Add user_name / channel_name / workspace_name (None when unknown)."""
        users = self.users([str(r.get("user") or "") for r in rows])
        convs = self.conversations([str(r.get("channel") or "") for r in rows])
        teams = self.workspaces([str(r.get("workspace") or "") for r in rows])
        for r in rows:
            u = r.get("user")
            r["user_name"] = "Dashboard admin" if u == DASHBOARD_ADMIN else users.get(u or "")
            r["channel_name"] = convs.get(r.get("channel") or "")
            r["workspace_name"] = teams.get(r.get("workspace") or "")
        return rows
