"""Single local admin for the v0 dashboard.

- The password comes from OSSDLP_ADMIN_PASSWORD. ``ossdlp serve`` generates one for the
  run (printed once) if it is missing.
- A successful login creates a server-side session: an httpOnly, SameSite=Strict cookie
  holds a random session id; nothing else about the session is in the browser.
- CSRF: every state-changing request must send the session's CSRF token in the
  ``X-CSRF-Token`` header (double submit: the token is also in a readable cookie).
  SameSite=Strict blocks cross-site cookies on top of that.
- Repeated wrong passwords from one address are throttled. Failed logins and lockouts go
  to the access log; successful logins are not recorded.
"""

from __future__ import annotations

import hmac
import secrets
import threading
import time
from dataclasses import dataclass

SESSION_COOKIE = "ossdlp_session"
CSRF_COOKIE = "ossdlp_csrf"
CSRF_HEADER = "x-csrf-token"
SESSION_TTL_SECONDS = 12 * 3600
MAX_FAILURES = 5
FAILURE_WINDOW_SECONDS = 15 * 60
ADMIN_PASSWORD_ENV = "OSSDLP_ADMIN_PASSWORD"  # noqa: S105 (env var name)


def generate_password() -> str:
    return secrets.token_urlsafe(18)


@dataclass
class Session:
    csrf: str
    expires_at: float


class AdminAuth:
    def __init__(self, password: str):
        if not password or len(password) < 12:
            raise ValueError(f"{ADMIN_PASSWORD_ENV} must be at least 12 characters")
        self._password = password.encode()
        self._sessions: dict[str, Session] = {}
        self._failures: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def throttled(self, client: str) -> bool:
        now = time.monotonic()
        with self._lock:
            recent = [t for t in self._failures.get(client, []) if now - t < FAILURE_WINDOW_SECONDS]
            self._failures[client] = recent
            return len(recent) >= MAX_FAILURES

    def failures(self, client: str) -> int:
        now = time.monotonic()
        with self._lock:
            return len(
                [t for t in self._failures.get(client, []) if now - t < FAILURE_WINDOW_SECONDS]
            )

    def check_password(self, client: str, password: str) -> bool:
        ok = hmac.compare_digest(password.encode(), self._password)
        if not ok:
            with self._lock:
                self._failures.setdefault(client, []).append(time.monotonic())
        return ok

    def create_session(self) -> tuple[str, str]:
        sid, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        with self._lock:
            self._sessions[sid] = Session(csrf=csrf, expires_at=time.time() + SESSION_TTL_SECONDS)
        return sid, csrf

    def get(self, sid: str | None) -> Session | None:
        if not sid:
            return None
        with self._lock:
            s = self._sessions.get(sid)
            if s and s.expires_at < time.time():
                del self._sessions[sid]
                return None
            return s

    def end(self, sid: str | None) -> None:
        if sid:
            with self._lock:
                self._sessions.pop(sid, None)
