"""In-memory stand-in for the Slack client, recording every call in order."""

from __future__ import annotations

from dataclasses import dataclass, field

from maskline.connectors.slack import SlackActionError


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

    def post_message(self, channel, text, thread_ts=None):
        self.calls.append(("post_message", channel, text, thread_ts))
        self._maybe_fail("post_message")

    def post_ephemeral(self, channel, user, text, thread_ts=None):
        self.calls.append(("post_ephemeral", channel, user, text, thread_ts))
        self._maybe_fail("post_ephemeral")

    def names(self):
        return [c[0] for c in self.calls]
