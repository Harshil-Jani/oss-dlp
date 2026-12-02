"""DMs and group DMs, received through the installing admin's user event subscription."""

import pytest

from ossdlp.connectors.slack import SlackConfig, SlackGuard
from ossdlp.connectors.slack.notices import MARKER
from tests import fixtures as fx
from tests.fakes import FakeSlackClient

ADMIN_USER = "UADMIN"
BOT_USER = "UBOT"
BOT_ID = "BBOT"
ADMIN_CHANNEL = "CADMIN"
SELF_DM = "DSELF"


@pytest.fixture
def client():
    return FakeSlackClient()


def make_guard(store, client, **cfg):
    config = SlackConfig.from_dict({"admin_channel": ADMIN_CHANNEL, **cfg})
    return SlackGuard(
        config,
        store,
        client,
        bot_user_id=BOT_USER,
        bot_id=BOT_ID,
        workspace="T1",
        admin_user_id=ADMIN_USER,
    )


def dm(text, *, user=ADMIN_USER, channel=SELF_DM, ts="1700000100.000100", ctype="im", **kw):
    return {
        "type": "message",
        "channel": channel,
        "channel_type": ctype,
        "user": user,
        "text": text,
        "ts": ts,
        **kw,
    }


def test_self_dm_secret_full_flow(store, client):
    guard = make_guard(store, client)
    result = guard.handle_event(dm(f"note to self {fx.AWS_KEY}"), event_id="EvDM1")
    assert result.action == "removed"

    assert client.names() == [
        "delete_message",
        "post_message_as_admin",
        "post_message",
        "post_message",
    ]
    # 1. Original deleted (admin user token) in the self-DM.
    assert client.calls[0] == ("delete_message", SELF_DM, "1700000100.000100")
    # 2. Masked notice posted in the SAME conversation, as the admin user.
    _, ch, text, thread = client.calls[1]
    assert (ch, thread) == (SELF_DM, None)
    assert text == (
        "[OSS-DLP] Removed: this message contained an AWS key `AKIA****WXYZ`. "
        "The original is locked in the vault."
    )
    # 3. Bot DMs the admin a rotate-this-key note (user id as channel).
    _, ch, note, _ = client.calls[2]
    assert ch == ADMIN_USER
    assert "IAM" in note and "7 days" in note
    # 4. Admin channel notice, which does not link the private conversation.
    assert client.calls[3][1] == ADMIN_CHANNEL
    assert SELF_DM not in client.calls[3][2]
    assert all(fx.AWS_KEY not in str(c) for c in client.calls)

    # Vault and audit exactly like channels.
    assert store.vault.unlock(result.vault_id, "UADMIN", "check").text == (
        f"note to self {fx.AWS_KEY}"
    )
    [row] = [r for r in store.audit.rows() if r["action"] == "remove"]
    assert (row["channel"], row["user"], row["entity_type"], row["result"]) == (
        SELF_DM,
        ADMIN_USER,
        "aws_access_key_id",
        "ok",
    )
    assert row["masked_snippet"] == "AKIA************WXYZ"
    assert row["fingerprint"] == store.audit.fingerprint(fx.AWS_KEY)
    assert " dm" in row["detail"]
    assert fx.AWS_KEY not in str(store.audit.rows())
    assert store.audit.verify_chain().ok


def test_masked_repost_echo_is_ignored_by_stored_ts(store, client):
    guard = make_guard(store, client)
    guard.handle_event(dm(f"x {fx.GITHUB_PAT}"))
    _, ch, text, _ = client.calls[1]
    posted_ts = "9000000000.000001"  # the fake's first returned ts
    n = len(client.calls)
    # Slack echoes the repost as an ordinary message from the admin user. Even with the
    # marker removed (to prove the ts check alone works), it is skipped.
    echo = dm(text.replace(MARKER, "").strip(), ts=posted_ts)
    assert guard.handle_event(echo).reason == "own repost"
    assert len(client.calls) == n


def test_marker_message_from_admin_ignored(store, client):
    guard = make_guard(store, client)
    result = guard.handle_event(dm(f"{MARKER} Removed: {fx.AWS_KEY}", ts="1700000200.0"))
    assert (result.action, result.reason) == ("ignored", "marker")
    assert client.calls == [] and store.audit.rows() == []


def test_marker_typed_by_someone_else_does_not_skip_scan(store, client):
    guard = make_guard(store, client)
    result = guard.handle_event(dm(f"{MARKER} {fx.AWS_KEY}", user="UOTHER", channel="DOTHER"))
    assert result.action == "alerted"


def test_other_persons_dm_alerts_only(store, client):
    guard = make_guard(store, client)
    result = guard.handle_event(dm(f"here is the key {fx.AWS_KEY}", user="URAVI", channel="DRAVI"))
    assert result.action == "alerted"
    assert client.names() == ["post_message"]
    ch, text = client.calls[0][1], client.calls[0][2]
    assert ch == ADMIN_CHANNEL
    assert text.startswith("<@URAVI> posted an AWS key `AKIA****WXYZ` in a direct message.")
    assert "someone else's message in a DM, so nothing was deleted" in text
    assert "DRAVI" not in text.split("<https")[0] and fx.AWS_KEY not in text
    assert store.vault.count() == 0
    [row] = store.audit.rows()
    assert (row["action"], row["result"]) == ("alert", "ok")


def test_group_dm_by_admin_is_removed_others_alert(store, client):
    guard = make_guard(store, client)
    own = dm(fx.STRIPE_LIVE, channel="GMPIM1", ctype="mpim", ts="1.1")
    assert guard.handle_event(own).action == "removed"
    assert client.calls[1][0:2] == ("post_message_as_admin", "GMPIM1")
    other = dm(fx.STRIPE_LIVE, channel="GMPIM1", ctype="mpim", ts="1.2", user="URAVI")
    assert guard.handle_event(other).action == "alerted"


def test_dm_thread_reply_keeps_thread(store, client):
    guard = make_guard(store, client)
    guard.handle_event(dm(fx.AWS_KEY, ts="5.2", thread_ts="5.1"))
    assert client.calls[1][3] == "5.1"


def test_dm_edit_adding_secret(store, client):
    guard = make_guard(store, client)
    edit = {
        "type": "message",
        "subtype": "message_changed",
        "channel": SELF_DM,
        "channel_type": "im",
        "message": {"user": ADMIN_USER, "text": f"oops {fx.SLACK_BOT}", "ts": "6.0"},
    }
    assert guard.handle_event(edit).action == "removed"
    assert "this edited message" in client.calls[1][2]


def test_dms_alert_mode(store, client):
    guard = make_guard(store, client, dms="alert")
    assert guard.handle_event(dm(fx.AWS_KEY)).reason == "dms are in alert mode"
    assert client.names() == ["post_message"]


def test_dms_off(store, client):
    guard = make_guard(store, client, dms="off")
    assert guard.handle_event(dm(fx.AWS_KEY)).reason == "dms off"
    assert client.calls == []


def test_low_confidence_in_self_dm_alerts(store, client):
    guard = make_guard(store, client)
    assert guard.handle_event(dm(f"ref {fx.aadhaar()}")).reason == "low confidence"


def test_bot_note_echo_in_bot_dm_ignored(store, client):
    guard = make_guard(store, client)
    echo = dm("I removed a message of yours", user=BOT_USER, bot_id=BOT_ID, channel="DBOT")
    assert guard.handle_event(echo).action == "ignored"


def test_dm_without_channel_type_detected_by_id(store, client):
    guard = make_guard(store, client)
    event = dm(fx.AWS_KEY)
    del event["channel_type"]
    assert guard.handle_event(event).action == "removed"
    assert client.calls[1][0] == "post_message_as_admin"


def test_dm_delete_failure(store, client):
    client.fail["delete_message"] = "cant_delete_message"
    result = make_guard(store, client).handle_event(dm(fx.AWS_KEY))
    assert result.action == "remove_failed"
    assert "post_message_as_admin" not in client.names()
    assert store.vault.count() == 0
    assert store.audit.rows()[-1]["result"] == "delete_failed"


def test_channels_unchanged_when_admin_posts_in_channel(store, client):
    guard = make_guard(store, client)
    event = {"type": "message", "channel": "C1", "channel_type": "channel",
             "user": ADMIN_USER, "text": fx.AWS_KEY, "ts": "7.0"}  # fmt: skip
    assert guard.handle_event(event).action == "removed"
    assert client.names()[:3] == ["delete_message", "post_message", "post_ephemeral"]


def test_dms_config_values():
    from ossdlp.connectors.slack.config import ConfigError, Mode

    assert SlackConfig.from_dict({}).dms is Mode.AUTO
    assert SlackConfig.from_dict({"dms": False}).dms is Mode.OFF  # bare off in YAML
    with pytest.raises(ConfigError):
        SlackConfig.from_dict({"dms": "delete"})


class _Names:
    def __init__(self, labels):
        self.labels = labels

    def conversations(self, ids):
        return {i: self.labels[i] for i in ids if i in self.labels}


def test_self_dm_alert_says_notes_to_self_and_uses_admin_permalink(store, client):
    config = SlackConfig.from_dict({"admin_channel": ADMIN_CHANNEL, "dms": "alert"})
    guard = SlackGuard(
        config, store, client, bot_user_id=BOT_USER, bot_id=BOT_ID, workspace="T1",
        admin_user_id=ADMIN_USER, names=_Names({SELF_DM: "Your DM (notes to self)"}),
    )  # fmt: skip
    guard.handle_event(dm(f"token {fx.GITHUB_PAT}", ts="1796245509.463929"))
    text = client.calls[-1][2]
    assert text.startswith(
        "<@UADMIN> posted a GitHub token `ghp_****q7R8` in your DM (notes to self). "
        "Alert mode: nothing was deleted."
    )
    assert "Open message" in text
    assert client.permalink_calls[0] == (SELF_DM, "1796245509.463929", True)  # admin token first


def test_dm_where_labels():
    from ossdlp.connectors.slack.notices import dm_where

    assert dm_where("Your DM (notes to self)", author_is_admin=True) == "in your DM (notes to self)"
    assert dm_where("DM with Ravi K", author_is_admin=True) == "in your DM with Ravi K"
    assert dm_where("DM with Ravi K", author_is_admin=False) == "in a DM to the admin"
    assert dm_where("Group DM: Asha, Ravi", author_is_admin=True) == "in a group DM (Asha, Ravi)"
    assert dm_where(None, author_is_admin=True) == "in a direct message"
