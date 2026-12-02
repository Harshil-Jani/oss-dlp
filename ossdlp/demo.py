"""``ossdlp demo``: a throwaway store full of obviously fake findings, served by the admin
dashboard on 127.0.0.1:8788 with no password, so OSS-DLP can be shown without Slack or
Telegram tokens.

The data is made by running the real Slack and Telegram guards over invented messages
with fake API clients, so every row has exactly the shape a live install writes. A clock
patch spreads them over the last 14 days. Every secret is fake (DEMO / FAKE markers,
public card test numbers, a made-up Aadhaar with a valid checksum) and every person and
channel is invented.
"""

from __future__ import annotations

import contextlib
import os
import random
import shutil
import sys
import tempfile
import threading
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

from ossdlp.connectors.slack import SlackConfig, SlackGuard
from ossdlp.connectors.telegram import TelegramConfig, TelegramError, TelegramGuard
from ossdlp.scanner.checksums import verhoeff_check_digit
from ossdlp.store import Store
from ossdlp.store.names import NameCache

DEMO_PORT = 8788
LOOPBACK = {"127.0.0.1", "localhost", "::1"}
WORKSPACE = "T0DEMO000"
ADMIN = "U0DEMOADMIN"
ALERTS_CHANNEL = "C0DEMOSEC"

SLACK_USERS = {
    ADMIN: "Demo Admin",
    "U0DEMO0001": "Asha (demo)",
    "U0DEMO0002": "Rahul (demo)",
    "U0DEMO0003": "Meera (demo)",
    "U0DEMO0004": "Kabir (demo)",
    "U0DEMO0005": "Neha (demo)",
}
SLACK_CHANNELS = {
    "C0DEMOENG": "#engineering",
    "C0DEMOSUP": "#support",
    "C0DEMOPAY": "#payments",
    "C0DEMOOPS": "#devops",
    ALERTS_CHANNEL: "#security-alerts",
    "D0DEMOSELF": "Your DM (notes to self)",
    "D0DEMOASHA": "DM with Asha (demo)",
}
TG_CHATS = {"-1000000000101": "Ops India", "-1000000000102": "Support L2"}
TG_USERS = {900001: "Ravi (demo)", 900002: "Sara (demo)", 900003: "Imran (demo)"}

_ALNUM = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"
_B32 = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"


# Fake values ------------------------------------------------------------------


def fake_values(rng: random.Random) -> dict[str, str]:
    """One fresh fake value per entity type. Each carries a DEMO/FAKE marker or is a
    public test number."""

    def pick(alphabet: str, n: int) -> str:
        return "".join(rng.choice(alphabet) for _ in range(n))

    aadhaar_base = "9999" + pick("0123456789", 7)
    aadhaar = aadhaar_base + verhoeff_check_digit(aadhaar_base)
    return {
        "aws": "AKIA" + "DEMOFAKEKEY2" + pick(_B32, 4),
        "github": "ghp_" + "DEMOfake" + pick(_ALNUM, 28),
        "stripe": "sk_live_" + "DEMOfake" + pick(_ALNUM, 16),
        "slack": "xoxb-0000000000-0000000000-" + "DEMOfake" + pick(_ALNUM, 16),
        "pem": (
            "-----BEGIN RSA PRIVATE KEY-----\n"
            "DEMOFAKEKEYDEMOFAKEKEYDEMOFAKEKEYDEMOFAKEKEYDEMOFAKEKEYDEMOFAKE\n"
            "NOTAREALKEYNOTAREALKEYNOTAREALKEYNOTAREALKEYNOTAREALKEYNOTAREAL\n"
            "-----END RSA PRIVATE KEY-----"
        ),
        "db": f"postgres://demo_user:DemoFakePass{pick('0123456789', 3)}@db.demo.internal:5432/app",
        "jwt": "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJkZW1vLXVzZXIiLCJkZW1vIjp0cnVlfQ."
        + "DEMOfakeSignature"
        + pick(_ALNUM, 10),
        "pan": "FAKPD" + pick("0123456789", 4) + "Z",
        "aadhaar": f"{aadhaar[:4]} {aadhaar[4:8]} {aadhaar[8:]}",
        "aadhaar_bare": aadhaar,
        "card": rng.choice(["4111 1111 1111 1111", "5555 5555 5555 4444", "4242 4242 4242 4242"]),
    }


TEMPLATES = [
    ("aws", "here are the prod creds for the deploy script {v}"),
    ("aws", "AWS_ACCESS_KEY_ID={v} pls dont share"),
    ("github", "use my token for now {v}"),
    ("stripe", "stripe live key for the webhook test: {v}"),
    ("slack", "bot token is {v}, rotate later"),
    ("pem", "server key below\n{v}"),
    ("db", "connect with {v}"),
    ("jwt", "Authorization: Bearer {v}"),
    ("pan", "customer PAN {v} for the refund"),
    ("aadhaar", "KYC doc, aadhaar {v}"),
    ("card", "card on file {v} exp 12/29"),
    ("aadhaar_bare", "ref no {v}"),  # bare 12 digits: low confidence, alert only
]


# Fake clients --------------------------------------------------------------------


class _FakeSlack:
    """Accepts every call; ``fail_next_delete`` makes one delete fail like Slack would."""

    def __init__(self) -> None:
        self.fail_next_delete: str | None = None
        self._n = 0

    def delete_message(self, channel: str, ts: str) -> None:
        if self.fail_next_delete:
            from ossdlp.connectors.slack import SlackActionError

            code, self.fail_next_delete = self.fail_next_delete, None
            raise SlackActionError(code)

    def _post(self, *a: Any, **k: Any) -> str:
        self._n += 1
        return f"1999999999.{self._n:06d}"

    post_message = _post
    post_message_as_admin = _post

    def post_ephemeral(self, *a: Any, **k: Any) -> None:
        return None

    def permalink(self, *a: Any, **k: Any) -> str | None:
        return None


class _FakeTelegram:
    def __init__(self) -> None:
        self.fail_next_delete = False
        self._n = 0

    def get_me(self) -> dict[str, Any]:
        return {"id": 1, "username": "ossdlp_demo_bot"}

    def get_updates(self, offset: int | None, timeout: int) -> list[dict[str, Any]]:
        return []

    def delete_message(self, chat_id: str, message_id: int) -> None:
        if self.fail_next_delete:
            self.fail_next_delete = False
            raise TelegramError(400, "Bad Request: message can't be deleted")

    def send_message(self, chat_id: str, text: str, *, thread_id: int | None = None) -> int:
        if chat_id.isdigit():  # a DM to an author who never started the bot
            raise TelegramError(403, "Forbidden: bot can't initiate conversation with a user")
        self._n += 1
        return self._n


# Clock ---------------------------------------------------------------------------

_CLOCK_MODULES = ("audit", "vault", "access", "events", "names")


@contextlib.contextmanager
def frozen_at(when: datetime) -> Iterator[None]:
    """Make the store write ``when`` as its timestamp (used only while seeding)."""
    import importlib

    mods = [importlib.import_module(f"ossdlp.store.{m}") for m in _CLOCK_MODULES]
    saved = [m.utcnow for m in mods]
    try:
        for m in mods:
            m.utcnow = lambda: when  # type: ignore[attr-defined]
        yield
    finally:
        for m, f in zip(mods, saved, strict=True):
            m.utcnow = f  # type: ignore[attr-defined]


# Seeder --------------------------------------------------------------------------


class Demo:
    def __init__(self, store: Store, *, seed: int | None = 7):
        self.store = store
        self.rng = random.Random(seed)  # noqa: S311 (fake data, not security)
        self.slack_client = _FakeSlack()
        self.tg_api = _FakeTelegram()
        self.slack = SlackGuard(
            SlackConfig.from_dict(
                {
                    "mode": "auto",
                    "dms": "auto",
                    "admin_channel": ALERTS_CHANNEL,
                    "channels": {"C0DEMOSUP": "alert"},
                }
            ),  # fmt: skip
            store,
            self.slack_client,
            bot_user_id="U0DEMOBOT",
            bot_id="B0DEMOBOT",
            workspace=WORKSPACE,
            admin_user_id=ADMIN,
        )
        self.telegram = TelegramGuard(
            TelegramConfig.from_dict({"telegram": {"chats": {"-1000000000102": "alert"}}}),
            store,
            self.tg_api,
            bot_id=1,
        )
        self._ts = 1_700_000_000.0
        self._tg_msg = 100
        self._update = 1

    def _names(self) -> None:
        cache = NameCache(self.store.audit.db_path)
        for uid, name in SLACK_USERS.items():
            cache.put(uid, "user", name)
        for cid, name in SLACK_CHANNELS.items():
            cache.put(cid, "conversation", name)
        cache.put(WORKSPACE, "workspace", "Demo Workspace")
        for cid, title in TG_CHATS.items():
            cache.put(cid, "telegram_chat", title)
        for uid, name in TG_USERS.items():
            cache.put(str(uid), "telegram_user", name)

    def one(self, *, fail: bool = False) -> Any:
        """Post one fake message through a guard. Returns the guard's result."""
        key, template = self.rng.choice(TEMPLATES)
        text = template.format(v=fake_values(self.rng)[key])
        if self.rng.random() < 0.7:
            channel = self.rng.choice(
                [
                    "C0DEMOENG",
                    "C0DEMOENG",
                    "C0DEMOSUP",
                    "C0DEMOPAY",
                    "C0DEMOOPS",
                    "D0DEMOSELF",
                    "D0DEMOASHA",
                ]
            )
            user = ADMIN if channel.startswith("D") else self.rng.choice(list(SLACK_USERS)[1:])
            self._ts += 1
            event: dict[str, Any] = {
                "type": "message", "channel": channel, "user": user, "text": text,
                "ts": f"{self._ts:.6f}",
            }  # fmt: skip
            if channel.startswith("D"):
                event["channel_type"] = "im"
            if fail:
                self.slack_client.fail_next_delete = "cant_delete_message"
            return self.slack.handle_event(event)
        chat = self.rng.choice(list(TG_CHATS))
        uid = self.rng.choice(list(TG_USERS))
        self._tg_msg += 1
        self._update += 1
        if fail:
            self.tg_api.fail_next_delete = True
        return self.telegram.handle_update(
            {
                "update_id": self._update,
                "message": {
                    "message_id": self._tg_msg,
                    "chat": {"id": int(chat), "type": "supergroup", "title": TG_CHATS[chat]},
                    "from": {"id": uid, "is_bot": False, "first_name": TG_USERS[uid]},
                    "text": text,
                },
            }
        )

    def seed(self, *, count: int = 40, days: int = 14, now: datetime | None = None) -> None:
        now = now or datetime.now(UTC)
        self._names()
        times = sorted(now - timedelta(days=self.rng.uniform(0, days - 0.05)) for _ in range(count))
        fail_at = {count // 3, (2 * count) // 3}
        vault_ids: list[str] = []
        for i, when in enumerate(times):
            with frozen_at(when):
                r = self.one(fail=i in fail_at)
            if getattr(r, "vault_id", None) and when > now - timedelta(days=6):
                vault_ids.append(r.vault_id)
        # A few people looked at originals, with a reason, and one failed login.
        reasons = [
            ("security@demo.example", "incident DEMO-12: confirm what was shared"),
            ("dashboard-admin", "author asked if the key was really live"),
            ("security@demo.example", "quarterly access review sample"),
        ]
        for vid, (actor, reason) in zip(vault_ids[-3:], reasons, strict=False):
            with frozen_at(now - timedelta(hours=self.rng.uniform(1, 30))):
                self.store.vault.unlock(vid, actor, reason, tool="admin")
        with frozen_at(now - timedelta(hours=5)):
            self.store.access.record(action="admin_login", result="failed", actor="203.0.113.7")
        with frozen_at(now - timedelta(minutes=1)):
            self.store.vault.purge_expired()
        self._names()  # rows written under the frozen clock would look stale


# Running -----------------------------------------------------------------------


def demo_status() -> dict[str, Any]:
    return {
        "connected": True,
        "demo": True,
        "bot": {"ok": True, "user_id": "U0DEMOBOT", "team_id": WORKSPACE, "team": "Demo Workspace",
                "granted_scopes": []},
        "admin": {"ok": True, "user_id": ADMIN, "granted_scopes": []},
    }  # fmt: skip


def _simulate(demo: Demo, stop: threading.Event, every: float) -> None:
    while not stop.wait(every):
        try:
            demo.one(fail=demo.rng.random() < 0.05)
        except Exception as e:  # keep the demo running
            print(f"simulate: {e}", file=sys.stderr)


def run(
    *, host: str | None, port: int, data: str | None, open_browser: bool, simulate: bool,
    every: float = 10.0,
) -> int:  # fmt: skip
    # Inside the image (OSSDLP_IN_CONTAINER=1) the demo must listen on 0.0.0.0 within the
    # container so Docker can publish it; the compose file and the documented `docker run`
    # publish it on the host's 127.0.0.1 only. Outside a container: localhost only.
    in_container = os.environ.get("OSSDLP_IN_CONTAINER") == "1"
    if host is None:
        host = "0.0.0.0" if in_container else "127.0.0.1"  # noqa: S104 (container only)
    if host not in LOOPBACK and not (in_container and host == "0.0.0.0"):  # noqa: S104
        print("error: the demo has no password, so it only listens on localhost.", file=sys.stderr)
        return 2
    if in_container:
        open_browser = False  # no browser in the container; the host opens the URL

    import uvicorn

    from ossdlp.api import ApiDeps, create_app
    from ossdlp.api.auth import AdminAuth, generate_password
    from ossdlp.connectors.slack.names import SlackNames

    tmp = None
    if data:
        os.makedirs(data, exist_ok=True)
        root = data
    else:
        tmp = root = tempfile.mkdtemp(prefix="ossdlp-demo-")
    db = os.path.join(root, "demo.db")
    store = Store.open(db, vault_key=os.urandom(32), hmac_key=os.urandom(32))
    import logging

    demo = Demo(store, seed=None)
    logging.getLogger("ossdlp").setLevel(logging.CRITICAL)  # the seeded failures are on purpose
    demo.seed()

    def restore(vault_id: str, actor: str, reason: str) -> tuple[str, str]:
        r = demo.slack.restore(vault_id, actor, reason)
        return r.action, r.reason

    app = create_app(
        ApiDeps(
            store=store,
            auth=AdminAuth(generate_password()),  # unused in demo mode
            demo=True,
            slack_status=demo_status,
            telegram_status=lambda: {
                "connected": True,
                "demo": True,
                "username": "ossdlp_demo_bot",
            },
            names=SlackNames(NameCache(db), None, None),
            restore=restore,
        )
    )
    shown = "127.0.0.1" if host in ("localhost", "0.0.0.0") else host  # noqa: S104
    url = f"http://{shown}:{port}"
    stop = threading.Event()
    if simulate:
        threading.Thread(target=_simulate, args=(demo, stop, every), daemon=True).start()
    if open_browser:
        import webbrowser

        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    print(f"OSS-DLP demo (fake data) on {url}  Ctrl+C to stop.", file=sys.stderr)
    try:
        uvicorn.run(app, host=host, port=port, log_level="warning", access_log=False)
    finally:
        stop.set()
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)
            print("demo data removed", file=sys.stderr)
    return 0
