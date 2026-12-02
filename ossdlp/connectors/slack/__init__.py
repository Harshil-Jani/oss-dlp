"""Slack connector: delete + masked repost for high-confidence finds, admin alerts otherwise."""

from .client import SlackActionError, SlackClient, SlackWebClient
from .config import Mode, SlackConfig
from .guard import GuardResult, SlackGuard

__all__ = [
    "GuardResult",
    "Mode",
    "SlackActionError",
    "SlackClient",
    "SlackConfig",
    "SlackGuard",
    "SlackWebClient",
]
