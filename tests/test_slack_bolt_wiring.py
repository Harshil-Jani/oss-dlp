"""Runs real Bolt middleware (authorization, ignoring-self) with Slack's HTTP calls
patched out, to check how events from the admin's user subscription are routed.

This does not prove what Slack sends over Socket Mode; payloads are written from
Slack's Events API docs."""

import json

import pytest
from slack_bolt.request import BoltRequest
from slack_sdk import WebClient
from slack_sdk.web import SlackResponse

from ossdlp.connectors.slack import SlackConfig
from ossdlp.connectors.slack.app import build
from tests import fixtures as fx

BOT_TOKEN = "xoxb" + "-1-2-fakebottoken"
ADMIN_TOKEN = "xoxp" + "-1-2-3-fakeadmintoken"
APP_TOKEN = "xapp" + "-1-fakeapptoken"


@pytest.fixture
def slack_calls(monkeypatch):
    calls = []

    def resp(client, data):
        return SlackResponse(
            client=client,
            http_verb="POST",
            api_url="https://slack.com/api/x",
            req_args={},
            data={"ok": True, **data},
            headers={"x-oauth-scopes": "chat:write"},
            status_code=200,
        )

    def auth_test(self, **kw):
        if self.token == BOT_TOKEN:
            return resp(self, {"user_id": "UBOT", "bot_id": "BBOT", "team_id": "T1"})
        return resp(self, {"user_id": "UADMIN", "team_id": "T1"})

    def chat_delete(self, **kw):
        calls.append(("chat_delete", self.token, kw["channel"]))
        return resp(self, {})

    def chat_post(self, **kw):
        calls.append(("chat_postMessage", self.token, kw["channel"], kw["text"]))
        return resp(self, {"ts": "9.000001"})

    def chat_ephemeral(self, **kw):
        calls.append(("chat_postEphemeral", self.token, kw["channel"]))
        return resp(self, {})

    monkeypatch.setattr(WebClient, "auth_test", auth_test)
    monkeypatch.setattr(WebClient, "chat_delete", chat_delete)
    monkeypatch.setattr(WebClient, "chat_postMessage", chat_post)
    monkeypatch.setattr(WebClient, "chat_postEphemeral", chat_ephemeral)
    return calls


def envelope(event, *, event_id, authorized_user, is_bot):
    return {
        "token": "unused",
        "team_id": "T1",
        "api_app_id": "A1",
        "type": "event_callback",
        "event_id": event_id,
        "event_time": 1700000000,
        "event": event,
        "authorizations": [
            {"team_id": "T1", "user_id": authorized_user, "is_bot": is_bot,
             "is_enterprise_install": False}
        ],
    }  # fmt: skip


def dispatch(app, body):
    return app.dispatch(BoltRequest(body=json.dumps(body), mode="socket_mode"))


@pytest.fixture
def app(store, slack_calls):
    env = {
        "SLACK_BOT_TOKEN": BOT_TOKEN,
        "SLACK_APP_TOKEN": APP_TOKEN,
        "SLACK_ADMIN_USER_TOKEN": ADMIN_TOKEN,
    }
    app, guard = build(
        SlackConfig.from_dict({}), store, env, app_kwargs={"process_before_response": True}
    )
    assert guard.admin_user_id == "UADMIN"
    return app


def test_admin_self_dm_via_user_subscription_uses_admin_token(app, slack_calls):
    event = {"type": "message", "channel": "DSELF", "channel_type": "im", "user": "UADMIN",
             "text": f"note {fx.AWS_KEY}", "ts": "1700000000.000100"}  # fmt: skip
    resp = dispatch(app, envelope(event, event_id="Ev1", authorized_user="UADMIN", is_bot=False))
    assert resp.status == 200
    assert slack_calls[0] == ("chat_delete", ADMIN_TOKEN, "DSELF")
    assert slack_calls[1][:3] == ("chat_postMessage", ADMIN_TOKEN, "DSELF")
    assert slack_calls[1][3].startswith("[OSS-DLP] Removed:")
    assert slack_calls[2][:3] == ("chat_postMessage", BOT_TOKEN, "UADMIN")


def test_echo_of_admin_repost_is_not_acted_on(app, slack_calls):
    first = {"type": "message", "channel": "DSELF", "channel_type": "im", "user": "UADMIN",
             "text": fx.AWS_KEY, "ts": "1700000000.000100"}  # fmt: skip
    dispatch(app, envelope(first, event_id="Ev1", authorized_user="UADMIN", is_bot=False))
    n = len(slack_calls)
    echo = {"type": "message", "channel": "DSELF", "channel_type": "im", "user": "UADMIN",
            "text": "[OSS-DLP] Removed: ...", "ts": "9.000001"}  # fmt: skip
    dispatch(app, envelope(echo, event_id="Ev2", authorized_user="UADMIN", is_bot=False))
    assert len(slack_calls) == n


def test_bot_own_note_dropped_before_guard(app, slack_calls):
    event = {"type": "message", "channel": "DBOT", "channel_type": "im", "user": "UBOT",
             "bot_id": "BBOT", "text": fx.AWS_KEY, "ts": "1.0"}  # fmt: skip
    dispatch(app, envelope(event, event_id="Ev3", authorized_user="UADMIN", is_bot=False))
    assert slack_calls == []


def test_channel_event_still_uses_bot_for_notices(app, slack_calls):
    event = {"type": "message", "channel": "C1", "channel_type": "channel", "user": "UASHA",
             "text": fx.AWS_KEY, "ts": "2.0"}  # fmt: skip
    dispatch(app, envelope(event, event_id="Ev4", authorized_user="UBOT", is_bot=True))
    assert slack_calls[0] == ("chat_delete", ADMIN_TOKEN, "C1")
    assert slack_calls[1][:3] == ("chat_postMessage", BOT_TOKEN, "C1")
    assert slack_calls[2] == ("chat_postEphemeral", BOT_TOKEN, "C1")
