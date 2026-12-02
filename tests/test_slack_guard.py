import pytest

from ossdlp.connectors.slack import SlackConfig, SlackGuard
from ossdlp.connectors.slack.config import Mode
from tests import fixtures as fx
from tests.fakes import FakeSlackClient

BOT_USER = "UBOT"
BOT_ID = "BBOT"
ADMIN = "CADMIN"


@pytest.fixture
def client():
    return FakeSlackClient()


def make_guard(store, client, **cfg):
    config = SlackConfig.from_dict({"admin_channel": ADMIN, **cfg})
    return SlackGuard(config, store, client, bot_user_id=BOT_USER, bot_id=BOT_ID, workspace="T1")


def msg(text, *, channel="C1", user="U1", ts="1700000000.000100", **extra):
    return {"type": "message", "channel": channel, "user": user, "text": text, "ts": ts, **extra}


def test_secret_in_channel_full_flow(store, client):
    guard = make_guard(store, client)
    result = guard.handle_event(msg(f"prod key {fx.AWS_KEY} pls"))

    assert result.action == "removed"
    assert client.names() == ["delete_message", "post_message", "post_ephemeral", "post_message"]
    assert client.calls[0] == ("delete_message", "C1", "1700000000.000100")
    _, ch, text, thread = client.calls[1]
    assert (ch, thread) == ("C1", None)
    assert text == "<@U1>'s message was removed: it contained an AWS key `AKIA****WXYZ`."
    _, ch, user, note, _ = client.calls[2]
    assert (ch, user) == ("C1", "U1")
    assert "IAM" in note and "7 days" in note
    assert client.calls[3][1] == ADMIN
    assert result.vault_id in client.calls[3][2]

    # Nothing sent to Slack contains the raw key.
    assert all(fx.AWS_KEY not in str(c) for c in client.calls)

    # Vault holds the original, unlockable with a logged reason.
    entry = store.vault.unlock(result.vault_id, "UADMIN", "verify test")
    assert entry.text == f"prod key {fx.AWS_KEY} pls"

    rows = store.audit.rows()
    remove = [r for r in rows if r["action"] == "remove"]
    assert len(remove) == 1
    r = remove[0]
    assert (r["tool"], r["workspace"], r["channel"], r["user"]) == ("slack", "T1", "C1", "U1")
    assert (r["entity_type"], r["result"]) == ("aws_access_key_id", "ok")
    assert r["masked_snippet"] == "AKIA************WXYZ"
    assert r["fingerprint"] == store.audit.fingerprint(fx.AWS_KEY)
    assert fx.AWS_KEY not in str(rows)
    assert store.audit.verify_chain().ok


def test_thread_reply_keeps_thread_ts(store, client):
    guard = make_guard(store, client)
    event = msg("card 4111 1111 1111 1111", ts="1700000005.000200", thread_ts="1700000000.000100")
    assert guard.handle_event(event).action == "removed"
    assert client.calls[0] == ("delete_message", "C1", "1700000005.000200")
    assert client.calls[1][3] == "1700000000.000100"
    assert client.calls[2][4] == "1700000000.000100"


def test_thread_parent_reposts_top_level(store, client):
    guard = make_guard(store, client)
    ts = "1700000000.000100"
    guard.handle_event(msg(fx.GITHUB_PAT, ts=ts, thread_ts=ts))
    assert client.calls[1][3] is None


def test_edit_containing_secret(store, client):
    guard = make_guard(store, client)
    assert guard.handle_event(msg("here is the key")).action == "clean"
    edit = {
        "type": "message",
        "subtype": "message_changed",
        "channel": "C1",
        "hidden": True,
        "ts": "1700000009.000000",
        "message": {
            "type": "message",
            "user": "U1",
            "text": f"here is the key {fx.STRIPE_LIVE}",
            "ts": "1700000000.000100",
            "thread_ts": "1699999999.000001",
            "edited": {"user": "U1", "ts": "1700000009.000000"},
        },
        "previous_message": {"user": "U1", "text": "here is the key", "ts": "1700000000.000100"},
    }
    result = guard.handle_event(edit)
    assert result.action == "removed"
    assert client.calls[0] == ("delete_message", "C1", "1700000000.000100")
    assert client.calls[1][2].startswith("<@U1>'s edited message was removed")
    assert client.calls[1][3] == "1699999999.000001"


def test_unfurl_or_redelivery_handled_once(store, client):
    guard = make_guard(store, client, mode="alert")
    event = msg(f"PAN ABCPE1234F {fx.JWT}")
    assert guard.handle_event(event).action == "alerted"
    assert guard.handle_event(event).reason == "already handled"
    unfurl = {"type": "message", "subtype": "message_changed", "channel": "C1", "message": event}
    assert guard.handle_event(unfurl).reason == "already handled"
    assert client.names() == ["post_message"]


@pytest.mark.parametrize(
    "event",
    [
        msg(fx.AWS_KEY, user=BOT_USER),  # our own user id
        msg(fx.AWS_KEY, bot_id=BOT_ID),  # our own bot id
        msg(fx.AWS_KEY, user="UOTHER", bot_id="BOTHER"),  # another bot or integration
        {"type": "message", "subtype": "bot_message", "channel": "C1", "bot_id": "B2",
         "text": fx.AWS_KEY, "ts": "1.1"},
        {"type": "message", "subtype": "message_deleted", "channel": "C1", "ts": "1.2",
         "previous_message": {"user": "U1", "text": fx.AWS_KEY, "ts": "1.1"}},
        {"type": "message", "subtype": "channel_join", "channel": "C1", "user": "U1",
         "text": "joined", "ts": "1.3"},
        {"type": "message", "subtype": "message_changed", "channel": "C1",
         "message": {"bot_id": BOT_ID, "text": fx.AWS_KEY, "ts": "1.4"}},
    ],
)  # fmt: skip
def test_bot_and_system_messages_ignored(store, client, event):
    result = make_guard(store, client).handle_event(event)
    assert result.action == "ignored"
    assert client.calls == []
    assert store.audit.rows() == []


def test_own_repost_does_not_loop(store, client):
    guard = make_guard(store, client)
    guard.handle_event(msg(fx.AWS_KEY))
    repost_text = client.calls[1][2]
    n = len(client.calls)
    # Slack echoes the bot's repost back as a message event with bot_id set.
    echo = msg(repost_text, user=BOT_USER, bot_id=BOT_ID, ts="1700000001.000000")
    assert guard.handle_event(echo).action == "ignored"
    assert len(client.calls) == n


def test_low_confidence_alerts_only(store, client):
    guard = make_guard(store, client)
    result = guard.handle_event(msg(f"ref {fx.aadhaar()} done"))
    assert result.action == "alerted"
    assert client.names() == ["post_message"]
    ch, text = client.calls[0][1], client.calls[0][2]
    assert ch == ADMIN
    assert "Low confidence, so nothing was deleted." in text and "XXXXXXXX" in text
    assert "<#C1>" in text and "Open message" in text and "1700000000" not in text.split("|")[-1]
    assert fx.aadhaar() not in text
    [row] = store.audit.rows()
    assert (row["action"], row["result"], row["entity_type"]) == ("alert", "ok", "aadhaar")
    assert store.vault.count() == 0


def test_alert_mode_channel_does_not_delete(store, client):
    guard = make_guard(store, client, channels={"C1": "alert"})
    assert guard.handle_event(msg(fx.AWS_KEY)).action == "alerted"
    assert client.names() == ["post_message"]
    assert client.calls[0][1] == ADMIN


def test_channel_set_to_off(store, client):
    guard = make_guard(store, client, channels={"C1": Mode.OFF.value})
    assert guard.handle_event(msg(fx.AWS_KEY)).reason == "channel off"
    assert client.calls == [] and store.audit.rows() == []
    # Other channels still guarded.
    assert guard.handle_event(msg(fx.AWS_KEY, channel="C2")).action == "removed"


def test_delete_failure_does_not_claim_removal(store, client):
    client.fail["delete_message"] = "cant_delete_message"
    guard = make_guard(store, client)
    result = guard.handle_event(msg(fx.AWS_KEY))
    assert result.action == "remove_failed"
    assert client.names() == ["delete_message", "post_message"]
    assert client.calls[1][1] == ADMIN
    assert "cant_delete_message" in client.calls[1][2]
    assert "was removed" not in client.calls[1][2]
    assert store.vault.count() == 0
    [row] = store.audit.rows()
    assert row["result"] == "delete_failed"
    assert "cant_delete_message" in row["detail"]


def test_repost_failure_is_audited(store, client):
    client.fail["post_ephemeral"] = "user_not_in_channel"
    result = make_guard(store, client).handle_event(msg(fx.AWS_KEY))
    assert result.action == "removed"
    [row] = [r for r in store.audit.rows() if r["action"] == "remove"]
    assert "ephemeral_error:user_not_in_channel" in row["detail"]


def test_multiple_findings_one_vault_row_one_audit_row_each(store, client):
    text = f"PAN ABCPE1234F, key {fx.AWS_KEY}, aadhaar {fx.group4(fx.aadhaar())}"
    result = make_guard(store, client).handle_event(msg(text))
    assert result.action == "removed"
    assert store.vault.count() == 1
    rows = [r for r in store.audit.rows() if r["action"] == "remove"]
    assert [r["entity_type"] for r in rows] == ["pan", "aws_access_key_id", "aadhaar"]
    assert "a PAN `XXXXXX234F`" in client.calls[1][2]


def test_repost_never_echoes_message_body(store, client):
    make_guard(store, client).handle_event(msg(f"customer Riya Sharma, key {fx.AWS_KEY}"))
    assert all("Riya" not in str(c) for c in client.calls)


def test_no_admin_channel_still_removes(store, client):
    config = SlackConfig.from_dict({})
    guard = SlackGuard(config, store, client, bot_user_id=BOT_USER)
    assert guard.handle_event(msg(fx.AWS_KEY)).action == "removed"
    assert client.names() == ["delete_message", "post_message", "post_ephemeral"]
    low = guard.handle_event(msg(f"ref {fx.aadhaar()}", ts="2.0"))
    assert low.action == "alerted"
    row = store.audit.rows()[-1]
    assert row["result"] == "failed" and "no_admin_channel" in row["detail"]


def test_replay_after_restart_does_not_act_twice(db_path, client):
    """Same event delivered again after the process (store + guard) is re-created."""
    from ossdlp.store import Store
    from tests.conftest import HMAC_KEY, VAULT_KEY

    event = msg(fx.AWS_KEY)
    first = make_guard(Store.open(db_path, vault_key=VAULT_KEY, hmac_key=HMAC_KEY), client)
    assert first.handle_event(event, event_id="Ev01").action == "removed"
    n = len(client.calls)

    # "Restart": brand new Store and SlackGuard objects over the same database file.
    restarted_store = Store.open(db_path, vault_key=VAULT_KEY, hmac_key=HMAC_KEY)
    restarted = make_guard(restarted_store, FakeSlackClient())
    again = restarted.handle_event(event, event_id="Ev01")
    assert (again.action, again.reason) == ("ignored", "already handled")
    # Slack retry with a different envelope but the same message is also caught.
    assert restarted.handle_event(event, event_id="Ev02").reason == "already handled"
    assert len(client.calls) == n
    assert restarted_store.vault.count() == 1
    assert len([r for r in restarted_store.audit.rows() if r["action"] == "remove"]) == 1


def test_same_event_id_is_never_processed_twice(store, client):
    guard = make_guard(store, client, mode="alert")
    assert guard.handle_event(msg(fx.AWS_KEY), event_id="Ev9").action == "alerted"
    # A different payload under an already-seen event_id is refused by the unique index.
    other = msg(fx.GITHUB_PAT, ts="1700000099.000000")
    assert guard.handle_event(other, event_id="Ev9").reason == "already handled"


def test_new_edit_with_new_value_still_acts(store, client):
    guard = make_guard(store, client, mode="alert")
    base = msg("pan ABCPE1234F", ts="5.0")
    guard.handle_event(base, event_id="E1")
    edit = {"type": "message", "subtype": "message_changed", "channel": "C1",
            "message": msg(f"pan ABCPE1234F and {fx.AWS_KEY}", ts="5.0")}  # fmt: skip
    assert guard.handle_event(edit, event_id="E2").action == "alerted"
    assert client.names() == ["post_message", "post_message"]


def test_events_table_holds_no_text(store, client, db_path):
    import sqlite3

    make_guard(store, client).handle_event(msg(f"secret {fx.AWS_KEY}"), event_id="Ev5")
    with sqlite3.connect(db_path) as conn:
        rows = conn.execute("SELECT * FROM events").fetchall()
    assert len(rows) == 1
    assert fx.AWS_KEY not in str(rows) and "secret" not in str(rows)


def test_events_pruned_after_30_days(store):
    from datetime import timedelta

    from ossdlp.store.audit import utcnow

    store.events.claim(tool="slack", workspace="T", channel="C", message_ts="1", content_digest="d")
    assert store.events.prune(now=utcnow() + timedelta(days=31)) == 1


def test_restore_sends_original_privately_to_author(store, client):
    guard = make_guard(store, client)
    removed = guard.handle_event(msg(f"deploy key {fx.AWS_KEY}", user="UASHA"))
    client.calls.clear()

    result = guard.restore(removed.vault_id, actor="UADMIN", reason="false positive, test key")
    assert result.action == "restored"
    # Exactly one post, addressed to the author's user id (bot DM), never the channel.
    [(name, channel, text, thread)] = client.calls
    assert (name, channel, thread) == ("post_message", "UASHA", None)
    assert fx.AWS_KEY in text and "Only you can see this" in text
    actions = [(r["action"], r["result"]) for r in store.access.rows()]
    assert actions == [("vault_unlock", "ok"), ("restore", "ok")]
    assert store.access.rows()[-1]["reason"] == "false positive, test key"
    assert {r["action"] for r in store.audit.rows()} == {"remove"}  # audit: detections only
    assert fx.AWS_KEY not in str(store.audit.rows()) + str(store.access.rows())


def test_restore_needs_reason(store, client):
    from ossdlp.store import VaultError

    guard = make_guard(store, client)
    removed = guard.handle_event(msg(fx.AWS_KEY))
    client.calls.clear()
    with pytest.raises(VaultError):
        guard.restore(removed.vault_id, actor="UADMIN", reason="")
    assert client.calls == []


def test_restore_failure_audited(store, client):
    guard = make_guard(store, client)
    removed = guard.handle_event(msg(fx.AWS_KEY))
    client.fail["post_message"] = "channel_not_found"
    assert guard.restore(removed.vault_id, "UADMIN", "r").action == "restore_failed"
    assert store.access.rows()[-1]["action"] == "restore"
    assert store.access.rows()[-1]["result"] == "failed"


def test_restore_repost_mode_not_available():
    from ossdlp.connectors.slack.config import ConfigError

    with pytest.raises(ConfigError):
        SlackConfig.from_dict({"restore": "repost"})


@pytest.mark.parametrize(
    ("encoded", "plain"),
    [
        (
            "db: postgres://app:<mailto:S3cretPw9@db.example.com|S3cretPw9@db.example.com>:5432/x",
            "db: postgres://app:S3cretPw9@db.example.com:5432/x",
        ),
        ("<https://example.com/a?b=1&amp;c=2>", "https://example.com/a?b=1&c=2"),
        ("<https://example.com|example.com>", "https://example.com"),
        ("<https://evil.example|click here>", "https://evil.example click here"),
        ("<@U1> <#C1|eng> <!here> &lt;b&gt;", "<@U1> <#C1|eng> <!here> <b>"),
    ],
)  # fmt: skip
def test_slack_text_normalised(encoded, plain):
    from ossdlp.connectors.slack.guard import slack_plain_text

    assert slack_plain_text(encoded) == plain


def test_db_url_wrapped_as_mailto_by_slack_is_caught(store, client):
    text = "prod db postgres://app:<mailto:S3cretPw9@db.example.com|S3cretPw9@db.example.com>/x"
    result = make_guard(store, client).handle_event(msg(text))
    assert result.action == "removed"
    assert [f.entity_type for f in result.findings] == ["db_connection_url"]
    # The vault keeps the message exactly as Slack sent it.
    assert store.vault.unlock(result.vault_id, "a", "r").text == text


def test_secret_inside_a_slack_link_label_is_caught(store, client):
    text = f"<https://example.com/?token={fx.GITHUB_PAT}|docs>"
    assert make_guard(store, client).handle_event(msg(text)).action == "removed"


def test_network_error_takes_the_failure_path(store):
    from unittest.mock import MagicMock

    from ossdlp.connectors.slack import SlackWebClient

    admin = MagicMock()
    admin.chat_delete.side_effect = TimeoutError("timed out")
    bot = MagicMock()
    guard = make_guard(store, SlackWebClient(bot=bot, admin=admin))
    result = guard.handle_event(msg(fx.AWS_KEY))
    assert (result.action, result.reason) == ("remove_failed", "transport_error:TimeoutError")
    assert store.vault.count() == 0
    assert store.audit.rows()[-1]["result"] == "delete_failed"
    bot.chat_postMessage.assert_called_once()  # admin alert only, no "was removed"
    assert bot.chat_postMessage.call_args.kwargs["channel"] == ADMIN


def test_alert_is_readable_no_raw_ts_with_permalink(store, client):
    guard = make_guard(store, client, mode="alert")
    guard.handle_event(msg(f"token {fx.GITHUB_PAT}", ts="1796245509.463929"))
    [(_, ch, text, _)] = client.calls
    assert ch == ADMIN
    assert text == (
        "<@U1> posted a GitHub token `ghp_****q7R8` in <#C1>. Alert mode: nothing was deleted. "
        "<https://slack.example/archives/C1/p1796245509463929|Open message>"
    )
    assert "message ts" not in text


def test_alert_without_permalink_still_posts(store, client):
    client.no_permalink = True
    make_guard(store, client, mode="alert").handle_event(msg(fx.GITHUB_PAT))
    text = client.calls[0][2]
    assert text.endswith("Alert mode: nothing was deleted.")
