"""The small set of Slack calls the guard needs, behind an interface so tests can use a
fake client.

Two tokens are involved:
- the bot token posts the masked repost, the private note and admin alerts;
- a workspace owner/admin USER token deletes the original, because a bot token can only
  delete the bot's own messages (see docs/connectors/slack.md).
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

    def post_message(self, channel: str, text: str, thread_ts: str | None = None) -> None: ...

    def post_ephemeral(
        self, channel: str, user: str, text: str, thread_ts: str | None = None
    ) -> None: ...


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

    def post_message(self, channel: str, text: str, thread_ts: str | None = None) -> None:
        try:
            self.bot.chat_postMessage(
                channel=channel, text=text, thread_ts=thread_ts, unfurl_links=False
            )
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
