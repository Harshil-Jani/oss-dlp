"""Run the Slack guard over Socket Mode (no public URL needed)."""

from __future__ import annotations

import logging
import os
import threading

from slack_bolt import App
from slack_bolt.adapter.socket_mode import SocketModeHandler
from slack_bolt.error import BoltError
from slack_sdk import WebClient
from slack_sdk.errors import SlackApiError, SlackClientError

from ossdlp.health import touch_heartbeat
from ossdlp.store import Store

from .client import SlackWebClient
from .config import SlackConfig
from .guard import SlackGuard

log = logging.getLogger(__name__)

REQUIRED_ENV = ("SLACK_BOT_TOKEN", "SLACK_APP_TOKEN", "SLACK_ADMIN_USER_TOKEN")
PURGE_INTERVAL_SECONDS = 3600
HEARTBEAT_SECONDS = 30


def _env() -> dict[str, str]:
    missing = [k for k in REQUIRED_ENV if not os.environ.get(k)]
    if missing:
        raise SystemExit(
            f"error: missing environment variables: {', '.join(missing)}. "
            "Set them in .env (see docs/SETUP.md)."
        )
    return {k: os.environ[k] for k in REQUIRED_ENV}


def _purge_loop(store: Store, stop: threading.Event) -> None:
    while not stop.is_set():
        try:
            n = store.vault.purge_expired()
            if n:
                log.info("purged %d expired vault entries", n)
            store.events.prune()
        except Exception:
            log.exception("vault purge failed")
        stop.wait(PURGE_INTERVAL_SECONDS)


def _heartbeat_loop(handler: SocketModeHandler, stop: threading.Event) -> None:
    """Touch the heartbeat file while the Socket Mode connection is up."""
    while not stop.is_set():
        try:
            if handler.client.is_connected():
                touch_heartbeat()
        except Exception:
            log.debug("heartbeat check failed", exc_info=True)
        stop.wait(HEARTBEAT_SECONDS)


def _slack_error(e: SlackClientError, which: str) -> SystemExit:
    """One readable line instead of a traceback. Never includes the token."""
    if isinstance(e, SlackApiError):
        code = e.response.get("error") if e.response is not None else None
        hint = {
            "invalid_auth": "the token is wrong or was revoked",
            "not_authed": "no token was sent",
            "account_inactive": "the app was uninstalled or the user deactivated",
            "token_revoked": "the token was revoked; reinstall the app",
        }.get(str(code), "see https://api.slack.com/methods for the error code")
        return SystemExit(f"error: Slack rejected {which}: {code} ({hint})")
    return SystemExit(f"error: cannot reach Slack with {which}: {type(e).__name__}: {e}")


def check_tokens(env: dict[str, str], client_factory=WebClient) -> None:
    """Check each token with its own call before Bolt starts, so a bad one is named in one
    line. (Bolt's own check raises a chained traceback that does not say which token.)"""
    for name, call in (
        ("SLACK_BOT_TOKEN", "auth_test"),
        ("SLACK_ADMIN_USER_TOKEN", "auth_test"),
        # Socket Mode URL; unused here, it expires on its own.
        ("SLACK_APP_TOKEN", "apps_connections_open"),
    ):
        try:
            client = client_factory(token=env[name])
            if call == "apps_connections_open":
                client.apps_connections_open(app_token=env[name])
            else:
                getattr(client, call)()
        except SlackClientError as e:
            raise _slack_error(e, name) from None


def _names(store: Store, bot: WebClient, admin: WebClient):
    from ossdlp.store.names import NameCache

    from .names import SlackNames

    return SlackNames(NameCache(store.audit.db_path), bot, admin)


def build(
    config: SlackConfig,
    store: Store,
    env: dict[str, str],
    *,
    app_kwargs: dict | None = None,
) -> tuple[App, SlackGuard]:
    """Wire the guard into a single-workspace Bolt app.

    Events from the bot's subscription (channels) and from the admin's user subscription
    (DMs) arrive on the same Socket Mode connection. Bolt authorizes every event with the
    bot token's auth.test, whichever subscription delivered it, so the guard does not use
    Bolt's context client: it holds its own bot client and admin client and picks the
    token per action. Bolt's ignoring-self middleware only drops events whose user is the
    bot user or whose bot_id is this bot, so the admin's own messages reach the guard.
    """
    app = App(token=env["SLACK_BOT_TOKEN"], **(app_kwargs or {}))
    auth = app.client.auth_test()
    admin = WebClient(token=env["SLACK_ADMIN_USER_TOKEN"])
    admin_auth = admin.auth_test()
    log.info(
        "bot user %s, admin user %s, workspace %s",
        auth.get("user_id"),
        admin_auth.get("user_id"),
        auth.get("team_id"),
    )
    guard = SlackGuard(
        config,
        store,
        SlackWebClient(bot=app.client, admin=admin),
        bot_user_id=auth.get("user_id"),
        bot_id=auth.get("bot_id"),
        workspace=auth.get("team_id"),
        admin_user_id=admin_auth.get("user_id"),
        names=_names(store, app.client, admin),
    )

    @app.event("message")
    def on_message(event, body, context):
        result = guard.handle_event(
            event, team_id=context.get("team_id"), event_id=body.get("event_id")
        )
        if result.action not in ("ignored", "clean"):
            log.info(
                "%s in %s: %s %s",
                result.action,
                event.get("channel"),
                [f.entity_type for f in result.findings],
                result.reason,
            )

    return app, guard


def main(config_path: str | None = None) -> None:
    logging.basicConfig(
        level=os.environ.get("OSSDLP_LOG_LEVEL", "INFO"),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    env = _env()
    config = SlackConfig.load(config_path)
    store = Store.open(expiry_days=config.vault_expiry_days)
    stop = threading.Event()
    threading.Thread(target=_purge_loop, args=(store, stop), daemon=True).start()
    check_tokens(env)
    try:
        app, _ = build(config, store, env)
    except (SlackClientError, BoltError) as e:
        stop.set()
        if isinstance(e, BoltError):
            raise SystemExit(f"error: Slack app setup failed: {e}") from None
        raise _slack_error(e, "SLACK_BOT_TOKEN or SLACK_ADMIN_USER_TOKEN") from None
    log.info("starting Socket Mode, default mode %s", config.mode.value)
    handler = SocketModeHandler(app, env["SLACK_APP_TOKEN"])
    threading.Thread(target=_heartbeat_loop, args=(handler, stop), daemon=True).start()
    try:
        handler.start()
    except SlackClientError as e:
        raise _slack_error(e, "SLACK_APP_TOKEN") from None
    finally:
        stop.set()


def restore(vault_id: str, actor: str, reason: str, config_path: str | None = None) -> int:
    """Send a removed original privately to its author. Needs only the bot token."""
    token = os.environ.get("SLACK_BOT_TOKEN")
    if not token:
        raise SystemExit("missing environment variable: SLACK_BOT_TOKEN")
    config = SlackConfig.load(config_path)
    store = Store.open(expiry_days=config.vault_expiry_days)
    guard = SlackGuard(config, store, SlackWebClient(bot=WebClient(token=token), admin=None))
    result = guard.restore(vault_id, actor, reason)
    print(f"{result.action}: {result.reason}")
    return 0 if result.action == "restored" else 1
