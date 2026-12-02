"""Full flow against the fake Slack client. Run with ``pytest -s`` to see the call log."""

import io

from maskline.connectors.slack import SlackConfig, SlackGuard
from tests import fixtures as fx
from tests.fakes import FakeSlackClient


def test_end_to_end_flow(store):
    client = FakeSlackClient()
    config = SlackConfig.from_dict(
        {"admin_channel": "CADMIN", "channels": {"CSUPPORT": "alert", "CRANDOM": "off"}}
    )
    guard = SlackGuard(config, store, client, bot_user_id="UBOT", bot_id="BBOT", workspace="T1")

    events = [
        ("secret in #eng", {"type": "message", "channel": "CENG", "user": "UASHA",
                            "ts": "1.000100", "text": f"use {fx.AWS_KEY} for prod"}),
        ("card in a thread", {"type": "message", "channel": "CENG", "user": "URAVI",
                              "ts": "1.000300", "thread_ts": "1.000200",
                              "text": "card 4111 1111 1111 1111 exp 12/27"}),
        ("bot echo of our repost", {"type": "message", "channel": "CENG", "user": "UBOT",
                                    "bot_id": "BBOT", "ts": "1.000400",
                                    "text": "<@UASHA>'s message was removed"}),
        ("bare 12 digits", {"type": "message", "channel": "CENG", "user": "UMEERA",
                            "ts": "1.000500", "text": f"ref {fx.aadhaar()}"}),
        ("PAN in alert channel", {"type": "message", "channel": "CSUPPORT", "user": "UDEV",
                                  "ts": "1.000600", "text": "PAN ABCPE1234F"}),
        ("key in off channel", {"type": "message", "channel": "CRANDOM", "user": "UDEV",
                                "ts": "1.000700", "text": fx.GITHUB_PAT}),
        ("edit adds a key", {"type": "message", "subtype": "message_changed",
                             "channel": "CENG", "ts": "1.000900",
                             "message": {"user": "UASHA", "ts": "1.000800",
                                         "text": f"oops {fx.SLACK_BOT}"}}),
    ]  # fmt: skip

    print("\n== events ==")
    for name, event in events:
        r = guard.handle_event(event)
        print(f"{name:26} -> {r.action:8} {r.reason}")

    print("\n== Slack calls (in order) ==")
    for call in client.calls:
        print("  " + " | ".join(str(x) for x in call).replace("\n", " / "))

    print("\n== audit log ==")
    buf = io.StringIO()
    store.audit.export_csv(buf)
    for line in buf.getvalue().splitlines():
        cols = line.split(",")
        print("  " + ",".join(cols[:12]))
    status = store.audit.verify_chain()
    print(f"\nchain ok={status.ok} rows={status.rows} vault entries={store.vault.count()}")

    assert [n for n in client.names()].count("delete_message") == 3
    assert status.ok
    raw_values = [
        fx.AWS_KEY,
        fx.SLACK_BOT,
        fx.GITHUB_PAT,
        "4111 1111 1111 1111",
        fx.aadhaar(),
        "ABCPE1234F",
    ]
    dump = str(client.calls) + buf.getvalue()
    assert not any(v in dump for v in raw_values)
