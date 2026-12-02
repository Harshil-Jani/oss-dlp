"""In-memory stand-in for the Slack client, recording every call in order."""

from __future__ import annotations

from dataclasses import dataclass, field

from ossdlp.connectors.slack import SlackActionError


@dataclass
class FakeSlackClient:
    calls: list[tuple] = field(default_factory=list)
    fail: dict[str, str] = field(default_factory=dict)  # method name -> Slack error code

    def _maybe_fail(self, name: str) -> None:
        if name in self.fail:
            raise SlackActionError(self.fail[name])

    def delete_message(self, channel, ts):
        self.calls.append(("delete_message", channel, ts))
        self._maybe_fail("delete_message")

    _next_ts: int = 0

    def _ts(self) -> str:
        self._next_ts += 1
        return f"9000000000.{self._next_ts:06d}"

    def post_message(self, channel, text, thread_ts=None):
        self.calls.append(("post_message", channel, text, thread_ts))
        self._maybe_fail("post_message")
        return self._ts()

    def post_message_as_admin(self, channel, text, thread_ts=None):
        self.calls.append(("post_message_as_admin", channel, text, thread_ts))
        self._maybe_fail("post_message_as_admin")
        return self._ts()

    def post_ephemeral(self, channel, user, text, thread_ts=None):
        self.calls.append(("post_ephemeral", channel, user, text, thread_ts))
        self._maybe_fail("post_ephemeral")

    no_permalink: bool = False
    permalink_calls: list = field(default_factory=list)

    def permalink(self, channel, ts, *, as_admin=False):
        self.permalink_calls.append((channel, ts, as_admin))
        if self.no_permalink:
            return None
        return f"https://slack.example/archives/{channel}/p{ts.replace('.', '')}"

    def names(self):
        return [c[0] for c in self.calls]
