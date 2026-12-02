"""Run the Telegram guard with long polling (getUpdates). No public URL needed."""

from __future__ import annotations

import logging
import os
import threading
import time

from ossdlp.health import touch_heartbeat
from ossdlp.store import Store

from .client import BotApi, HttpBotApi, TelegramError
from .config import TelegramConfig
from .guard import TelegramGuard

log = logging.getLogger(__name__)
POLL_TIMEOUT = 30
PURGE_INTERVAL_SECONDS = 3600


seen: set[int] = set()


def poll_once(api: BotApi, guard: TelegramGuard, offset: int | None) -> int | None:
    """Fetch one batch of updates, handle each, return the next offset."""
    updates = api.get_updates(offset, POLL_TIMEOUT)
    for u in updates:
        try:
            r = guard.handle_update(u)
            m = u.get("message") or u.get("edited_message") or {}
            chat = m.get("chat") or {}
            if r.action not in ("ignored", "clean"):
                log.info(
                    "%s in chat_id %s: %s %s",
                    r.action,
                    chat.get("id"),
                    [f.entity_type for f in r.findings],
                    r.reason,
                )
            elif chat.get("id") is not None and chat.get("id") not in seen:
                seen.add(chat["id"])
                log.info("seeing chat_id %s (%s)", chat["id"], chat.get("type"))
        except Exception:
            log.exception("failed to handle update %s", u.get("update_id"))
        offset = int(u["update_id"]) + 1
    return offset


def _purge_loop(store: Store, stop: threading.Event) -> None:
    while not stop.is_set():
        try:
            store.vault.purge_expired()
            store.events.prune()
        except Exception:
            log.exception("vault purge failed")
        stop.wait(PURGE_INTERVAL_SECONDS)


def main(config_path: str | None = None) -> None:
    logging.basicConfig(
        level=os.environ.get("OSSDLP_LOG_LEVEL", "INFO"),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        raise SystemExit(
            "error: missing environment variable: TELEGRAM_BOT_TOKEN. "
            "Set it in .env (see docs/connectors/telegram.md)."
        )
    config = TelegramConfig.load(config_path)
    store = Store.open(expiry_days=config.vault_expiry_days)
    api = HttpBotApi(token)
    try:
        me = api.get_me()
    except TelegramError as e:
        hint = {
            401: "the token is wrong or was revoked; get it from @BotFather",
            404: "the token is malformed; get it from @BotFather",
            0: "check the network or proxy",
        }.get(e.code, "see the Telegram Bot API error list")
        raise SystemExit(
            f"error: Telegram rejected TELEGRAM_BOT_TOKEN: {e.short} ({hint})"
        ) from None
    log.info(
        "telegram bot @%s (id %s), default mode %s",
        me.get("username"),
        me.get("id"),
        config.mode.value,
    )
    guard = TelegramGuard(config, store, api, bot_id=me.get("id"))
    touch_heartbeat()
    stop = threading.Event()
    threading.Thread(target=_purge_loop, args=(store, stop), daemon=True).start()
    offset: int | None = None
    backoff = 1.0
    try:
        while True:
            try:
                offset = poll_once(api, guard, offset)
                touch_heartbeat()
                backoff = 1.0
            except TelegramError as e:
                if e.code == 409:
                    log.error("409 Conflict: another poller or a webhook is active for this bot")
                else:
                    log.warning("getUpdates failed: %s", e.short)
                time.sleep(backoff)
                backoff = min(backoff * 2, 60)
    finally:
        stop.set()
