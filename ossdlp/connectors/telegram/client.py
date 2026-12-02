"""The few Telegram Bot API calls the guard needs, behind an interface so tests use a fake.

Plain httpx rather than python-telegram-bot: four JSON calls and a long-poll loop do not
need an async framework, and httpx is already in the dependency tree.

The bot token is part of every Bot API URL, so httpx's request logging is turned down to
WARNING: an INFO log line would otherwise print the token.
"""

from __future__ import annotations

import logging
from typing import Any, Protocol

import httpx

logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)

API_BASE = "https://api.telegram.org"


class TelegramError(RuntimeError):
    """A Bot API call failed. ``code`` is the HTTP-style error_code (400, 403, 409, ...)."""

    def __init__(self, code: int, description: str):
        super().__init__(f"{code}: {description}")
        self.code = code
        self.description = description

    @property
    def short(self) -> str:
        return f"{self.code} {self.description}"[:120]


class BotApi(Protocol):
    def get_me(self) -> dict[str, Any]: ...

    def get_updates(self, offset: int | None, timeout: int) -> list[dict[str, Any]]: ...

    def delete_message(self, chat_id: str, message_id: int) -> None: ...

    def send_message(
        self, chat_id: str, text: str, *, thread_id: int | None = None
    ) -> int | None: ...


class HttpBotApi:
    def __init__(self, token: str, *, base: str = API_BASE, timeout: float = 40.0):
        if not token:
            raise ValueError("TELEGRAM_BOT_TOKEN is empty")
        self._url = f"{base}/bot{token}"
        self._http = httpx.Client(timeout=timeout)

    def _call(self, method: str, payload: dict[str, Any] | None = None) -> Any:
        try:
            r = self._http.post(f"{self._url}/{method}", json=payload or {})
        except httpx.HTTPError as e:  # network: never include the URL (it has the token)
            raise TelegramError(0, f"network error: {type(e).__name__}") from None
        try:
            body = r.json()
        except ValueError:
            raise TelegramError(r.status_code, "non-JSON response") from None
        if not body.get("ok"):
            raise TelegramError(
                int(body.get("error_code") or r.status_code), str(body.get("description"))
            )
        return body.get("result")

    def get_me(self) -> dict[str, Any]:
        return self._call("getMe") or {}

    def get_updates(self, offset: int | None, timeout: int) -> list[dict[str, Any]]:
        payload: dict[str, Any] = {
            "timeout": timeout,
            "allowed_updates": ["message", "edited_message"],
        }
        if offset is not None:
            payload["offset"] = offset
        return self._call("getUpdates", payload) or []

    def delete_message(self, chat_id: str, message_id: int) -> None:
        self._call("deleteMessage", {"chat_id": chat_id, "message_id": message_id})

    def send_message(self, chat_id: str, text: str, *, thread_id: int | None = None) -> int | None:
        payload: dict[str, Any] = {
            "chat_id": chat_id,
            "text": text,
            "parse_mode": "HTML",
            "link_preview_options": {"is_disabled": True},
        }
        if thread_id is not None:
            payload["message_thread_id"] = thread_id
        result = self._call("sendMessage", payload) or {}
        return result.get("message_id")
