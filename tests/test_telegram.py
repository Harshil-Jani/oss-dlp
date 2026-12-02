"""Telegram connector against a fake Bot API."""

from dataclasses import dataclass, field

import pytest

from ossdlp.connectors.telegram import TelegramConfig, TelegramError, TelegramGuard
from ossdlp.connectors.telegram.app import poll_once
from ossdlp.connectors.telegram.client import HttpBotApi
from tests import fixtures as fx

CHAT = "-1001234567890"
ADMIN_CHAT = "-1009999999999"
BOT_ID = 777


@dataclass
class FakeBotApi:
    calls: list[tuple] = field(default_factory=list)
    fail: dict[str, TelegramError] = field(default_factory=dict)
    dm_blocked: set[str] = field(default_factory=set)
    updates: list[list[dict]] = field(default_factory=list)
    _next_id: int = 5000

    def get_me(self):
        return {"id": BOT_ID, "username": "ossdlp_test_bot", "is_bot": True}

    def get_updates(self, offset, timeout):
        self.calls.append(("get_updates", offset, timeout))
        return self.updates.pop(0) if self.updates else []

    def delete_message(self, chat_id, message_id):
        self.calls.append(("delete_message", chat_id, message_id))
        if "delete_message" in self.fail:
            raise self.fail["delete_message"]

    def send_message(self, chat_id, text, *, thread_id=None):
        self.calls.append(("send_message", chat_id, text, thread_id))
        if chat_id in self.dm_blocked:
            raise TelegramError(403, "Forbidden: bot can't initiate conversation with a user")
        if "send_message" in self.fail:
            raise self.fail["send_message"]
        self._next_id += 1
        return self._next_id

    def names(self):
        return [c[0] for c in self.calls]


def guard(store, api, **tg):
    cfg = TelegramConfig.from_dict({"telegram": {"admin_chat": ADMIN_CHAT, **tg}})
    return TelegramGuard(cfg, store, api, bot_id=BOT_ID)


def upd(text=None, *, update_id=1, message_id=42, user_id=1001, first="Asha", chat=CHAT,
        chat_type="supergroup", title="Eng team", edited=False, edit_date=None, caption=None,
        topic=None, is_bot=False, sender_chat=None):  # fmt: skip
    m = {
        "message_id": message_id,
        "date": 1764720000,
        "chat": {"id": int(chat), "type": chat_type, "title": title},
        "from": {"id": user_id, "is_bot": is_bot, "first_name": first},
    }
    if text is not None:
        m["text"] = text
    if caption is not None:
        m["caption"] = caption
        m["photo"] = [{"file_id": "x"}]
    if topic is not None:
        m["message_thread_id"] = topic
        m["is_topic_message"] = True
    if sender_chat:
        m["sender_chat"] = sender_chat
    if edited:
        m["edit_date"] = edit_date or 1764720100
    return {"update_id": update_id, ("edited_message" if edited else "message"): m}


@pytest.fixture
def api():
    return FakeBotApi()


def test_secret_in_group_full_flow(store, api):
    r = guard(store, api).handle_update(upd(f"prod key {fx.AWS_KEY}"))
    assert r.action == "removed"
    assert api.names() == ["delete_message", "send_message", "send_message", "send_message"]
    assert api.calls[0] == ("delete_message", CHAT, 42)
    _, chat, notice, thread = api.calls[1]
    assert (chat, thread) == (CHAT, None)
    assert notice == (
        "[OSS-DLP] Removed a message from Asha: it contained an AWS key <code>AKIA****WXYZ</code>."
    )
    _, dm_chat, note, _ = api.calls[2]
    assert dm_chat == "1001" and "IAM" in note and "Eng team" in note
    assert api.calls[3][1] == ADMIN_CHAT and r.vault_id in api.calls[3][2]
    assert all(fx.AWS_KEY not in str(c) for c in api.calls)
    assert store.vault.unlock(r.vault_id, "a", "r").text == f"prod key {fx.AWS_KEY}"
    [row] = store.audit.rows()
    assert (row["tool"], row["workspace"], row["channel"], row["user"]) == (
        "telegram",
        CHAT,
        CHAT,
        "1001",
    )
    assert (row["action"], row["result"], row["entity_type"]) == (
        "remove",
        "ok",
        "aws_access_key_id",
    )
    assert row["fingerprint"] == store.audit.fingerprint(fx.AWS_KEY)
    assert store.audit.verify_chain().ok


def test_names_cached_for_dashboard(store, api):
    from ossdlp.store.names import NameCache

    guard(store, api).handle_update(upd(fx.AWS_KEY, first="Asha", title="Eng team"))
    assert NameCache(store.audit.db_path).get([CHAT, "1001"]) == {CHAT: "Eng team", "1001": "Asha"}


def test_author_never_started_bot_dm_skipped(store, api):
    api.dm_blocked.add("1001")
    r = guard(store, api).handle_update(upd(fx.GITHUB_PAT))
    assert r.action == "removed" and "dm_skipped" in r.reason
    assert store.audit.rows()[0]["result"] == "ok"
    assert "dm_skipped" in store.audit.rows()[0]["detail"]


def test_topic_reply_keeps_thread(store, api):
    guard(store, api).handle_update(upd(fx.AWS_KEY, topic=17))
    assert api.calls[1][3] == 17
    assert "topic:17" in store.audit.rows()[0]["detail"]


def test_reply_thread_in_non_forum_group_not_passed(store, api):
    u = upd(fx.AWS_KEY)
    u["message"]["message_thread_id"] = 40  # reply thread, not a forum topic
    guard(store, api).handle_update(u)
    assert api.calls[1][3] is None


def test_caption_on_media_scanned(store, api):
    r = guard(store, api).handle_update(upd(caption=f"screenshot, key {fx.STRIPE_LIVE}"))
    assert r.action == "removed"


def test_edited_message_with_secret(store, api):
    g = guard(store, api)
    assert g.handle_update(upd("hello", update_id=1)).action == "clean"
    r = g.handle_update(upd(f"hello {fx.SLACK_BOT}", update_id=2, edited=True))
    assert r.action == "removed"
    assert "an edited message" in api.calls[1][2]


def test_redelivered_update_acts_once_new_edit_acts_again(store, api):
    g = guard(store, api, mode="alert")
    u = upd(fx.AWS_KEY, update_id=5)
    assert g.handle_update(u).action == "alerted"
    assert g.handle_update(u).reason == "already handled"
    e1 = upd(f"{fx.AWS_KEY} again", update_id=6, edited=True, edit_date=1764720200)
    assert g.handle_update(e1).action == "alerted"
    assert len([c for c in api.calls if c[0] == "send_message"]) == 2


def test_low_confidence_alerts_admin_chat_only(store, api):
    r = guard(store, api).handle_update(upd(f"ref {fx.aadhaar()}"))
    assert r.action == "alerted"
    [(name, chat, text, _)] = api.calls
    assert (name, chat) == ("send_message", ADMIN_CHAT)
    assert text.startswith("Asha posted an Aadhaar number <code>XXXXXXXX")
    assert "Low confidence, so nothing was deleted." in text
    assert 'href="https://t.me/c/1234567890/42"' in text
    assert store.vault.count() == 0


def test_alert_mode_without_admin_chat_posts_nothing(store, api):
    cfg = TelegramConfig.from_dict({"telegram": {"mode": "alert"}})
    r = TelegramGuard(cfg, store, api).handle_update(upd(fx.AWS_KEY))
    assert r.action == "alerted" and api.calls == []
    [row] = store.audit.rows()
    assert (row["action"], row["result"]) == ("alert", "ok")
    assert "no admin_chat" in row["detail"]


def test_chat_override_off_and_alert(store, api):
    g = guard(store, api, chats={CHAT: "off", "-1002": "alert"})
    assert g.handle_update(upd(fx.AWS_KEY)).reason == "chat off"
    assert g.handle_update(upd(fx.AWS_KEY, chat="-1002", update_id=2)).action == "alerted"
    assert "delete_message" not in api.names()


def test_delete_older_than_48h_is_a_failed_action(store, api):
    api.fail["delete_message"] = TelegramError(400, "Bad Request: message can't be deleted")
    r = guard(store, api).handle_update(upd(fx.AWS_KEY))
    assert r.action == "remove_failed"
    assert api.names() == ["delete_message", "send_message"]
    assert api.calls[1][1] == ADMIN_CHAT and "48 hours" in api.calls[1][2]
    assert "Removed" not in api.calls[1][2]
    assert store.vault.count() == 0
    [row] = store.audit.rows()
    assert row["result"] == "delete_failed" and "message can't be deleted" in row["detail"]


@pytest.mark.parametrize(
    "u",
    [
        upd(fx.AWS_KEY, chat_type="private", chat="1001"),
        upd(fx.AWS_KEY, chat_type="channel"),
        upd(fx.AWS_KEY, is_bot=True),
        upd(f"[OSS-DLP] Removed a message: {fx.AWS_KEY}"),
        {"update_id": 9, "callback_query": {}},
    ],
)
def test_ignored_updates(store, api, u):
    assert guard(store, api).handle_update(u).action == "ignored"
    assert api.calls == [] and store.audit.rows() == []


def test_anonymous_admin_message_removed_without_dm(store, api):
    u = upd(fx.AWS_KEY, sender_chat={"id": int(CHAT), "title": "Eng team", "type": "supergroup"})
    r = guard(store, api).handle_update(u)
    assert r.action == "removed"
    assert [c[1] for c in api.calls if c[0] == "send_message"] == [CHAT, ADMIN_CHAT]  # no DM


def test_html_in_names_is_escaped(store, api):
    guard(store, api).handle_update(upd(fx.AWS_KEY, first="<b>Eve</b>"))
    assert "&lt;b&gt;Eve&lt;/b&gt;" in api.calls[1][2]


def test_poll_once_advances_offset(store, api):
    api.updates = [[upd("hi", update_id=10), upd(fx.AWS_KEY, update_id=11, message_id=43)]]
    g = guard(store, api)
    assert poll_once(api, g, None) == 12
    assert api.calls[0] == ("get_updates", None, 30)
    assert ("delete_message", CHAT, 43) in api.calls


def test_config_parsing_and_slack_config_accepts_telegram_section():
    from ossdlp.connectors.slack.config import ConfigError, SlackConfig

    data = {"mode": "alert", "telegram": {"mode": "auto", "admin_chat": -100555,
                                          "chats": {-1001: "off"}}}  # fmt: skip
    t = TelegramConfig.from_dict(data)
    assert (t.mode.value, t.admin_chat, t.mode_for("-1001").value) == ("auto", "-100555", "off")
    assert SlackConfig.from_dict(data).mode.value == "alert"
    assert TelegramConfig.from_dict({}).mode.value == "auto"
    with pytest.raises(ConfigError):
        TelegramConfig.from_dict({"telegram": {"typo": 1}})


def test_http_client_errors_never_contain_token(monkeypatch):
    import httpx

    token = "123456" + ":" + "AAH" + "x" * 30
    api = HttpBotApi(token)

    def boom(*a, **k):
        raise httpx.ConnectError("fail")

    monkeypatch.setattr(api._http, "post", boom)
    with pytest.raises(TelegramError) as e:
        api.get_me()
    assert token not in str(e.value)

    class R:
        status_code = 403

        def json(self):  # noqa: E301
            return {"ok": False, "error_code": 403, "description": "Forbidden: bot was blocked"}

    monkeypatch.setattr(api._http, "post", lambda *a, **k: R())
    with pytest.raises(TelegramError) as e:
        api.send_message("1", "x")
    assert e.value.code == 403 and token not in str(e.value)
