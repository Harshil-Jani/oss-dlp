"""The small set of Slack calls the guard needs, behind an interface so tests can use a
fake client.

Two tokens are involved:
- the bot token posts the masked repost, the private note and admin alerts;
- a workspace owner/admin USER token deletes the original, because a bot token can only
  delete the bot's own messages (see docs/connectors/slack.md). In the admin's own DMs,
  where the bot is not a member, the same user token also posts the masked notice.
"""

from __future__ import annotations

from typing import Protocol

from slack_sdk import WebClient
from slack_sdk.errors import SlackApiError


class SlackActionError(RuntimeError):
    """A Slack call failed. ``code`` is Slack's error string, e.g. ``cant_delete_message``."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class SlackClient(Protocol):
    def delete_message(self, channel: str, ts: str) -> None: ...

    def post_message(self, channel: str, text: str, thread_ts: str | None = None) -> str | None: ...

    def post_message_as_admin(
        self, channel: str, text: str, thread_ts: str | None = None
    ) -> str | None: ...

    def post_ephemeral(
        self, channel: str, user: str, text: str, thread_ts: str | None = None
    ) -> None: ...

    def permalink(self, channel: str, ts: str, *, as_admin: bool = False) -> str | None: ...


def _code(e: SlackApiError) -> str:
    try:
        return str(e.response["error"])
    except (KeyError, TypeError):
        return "unknown_error"


class SlackWebClient:
    """Real implementation over slack_sdk."""

    def __init__(self, bot: WebClient, admin: WebClient | None):
        self.bot = bot
        self.admin = admin

    def delete_message(self, channel: str, ts: str) -> None:
        if self.admin is None:
            raise SlackActionError("no_admin_user_token")
        try:
            self.admin.chat_delete(channel=channel, ts=ts)
        except SlackApiError as e:
            raise SlackActionError(_code(e)) from e
        except Exception as e:  # network errors, timeouts: same failure path as API errors
            raise SlackActionError(f"transport_error:{type(e).__name__}") from e

    def post_message(self, channel: str, text: str, thread_ts: str | None = None) -> str | None:
        """Post with the bot token. Returns the new message ts."""
        return self._post(self.bot, channel, text, thread_ts)

    def post_message_as_admin(
        self, channel: str, text: str, thread_ts: str | None = None
    ) -> str | None:
        """Post with the admin user token (used in the admin's own DMs). Returns the ts."""
        if self.admin is None:
            raise SlackActionError("no_admin_user_token")
        return self._post(self.admin, channel, text, thread_ts)

    def _post(
        self, client: WebClient, channel: str, text: str, thread_ts: str | None
    ) -> str | None:
        try:
            resp = client.chat_postMessage(
                channel=channel, text=text, thread_ts=thread_ts, unfurl_links=False
            )
            ts = resp.get("ts") if resp is not None else None
            return str(ts) if ts else None
        except SlackApiError as e:
            raise SlackActionError(_code(e)) from e
        except Exception as e:  # network errors, timeouts: same failure path as API errors
            raise SlackActionError(f"transport_error:{type(e).__name__}") from e

    def post_ephemeral(
        self, channel: str, user: str, text: str, thread_ts: str | None = None
    ) -> None:
        try:
            self.bot.chat_postEphemeral(channel=channel, user=user, text=text, thread_ts=thread_ts)
        except SlackApiError as e:
            raise SlackActionError(_code(e)) from e
        except Exception as e:  # network errors, timeouts: same failure path as API errors
            raise SlackActionError(f"transport_error:{type(e).__name__}") from e

    def permalink(self, channel: str, ts: str, *, as_admin: bool = False) -> str | None:
        """Link to a message (chat.getPermalink, no scope needed). None if unavailable."""
        client = self.admin if as_admin else self.bot
        if client is None:
            return None
        try:
            return str(client.chat_getPermalink(channel=channel, message_ts=ts)["permalink"])
        except Exception:  # not visible to this token, network: the alert goes out without it
            return None
