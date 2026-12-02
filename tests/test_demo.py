import collections
import os
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from ossdlp.demo import Demo, demo_status, run
from ossdlp.scanner import scan
from ossdlp.store import Store
from ossdlp.store.names import NameCache

TEST_CARDS = {"4111111111111111", "5555555555554444", "4242424242424242"}


@pytest.fixture
def seeded(tmp_path):
    store = Store.open(str(tmp_path / "demo.db"), vault_key=os.urandom(32), hmac_key=os.urandom(32))
    now = datetime.now(UTC)
    demo = Demo(store, seed=7)
    demo.seed(now=now)
    return store, demo, now


def test_counts_and_mix(seeded):
    store, _, now = seeded
    rows = store.audit.rows()
    assert len(rows) == 40
    assert {r["tool"] for r in rows} == {"slack", "telegram"}
    assert {r["action"] for r in rows} == {"remove", "alert"}
    results = collections.Counter(r["result"] for r in rows)
    assert results["delete_failed"] == 2
    assert len({r["entity_type"] for r in rows}) >= 8
    oldest = min(datetime.fromisoformat(r["ts"]) for r in rows)
    assert now - timedelta(days=14) <= oldest
    assert any(datetime.fromisoformat(r["ts"]) < now - timedelta(days=7) for r in rows)


def test_access_log_and_vault(seeded):
    store, _, _ = seeded
    actions = collections.Counter(r["action"] for r in store.access.rows())
    assert actions["vault_unlock"] >= 2 and actions["admin_login"] == 1
    assert all(r["reason"] for r in store.access.rows() if r["action"] == "vault_unlock")
    assert store.vault.count() > 0


def test_chains_verify(seeded):
    store, _, _ = seeded
    assert store.audit.verify_chain().ok
    assert store.access.verify_chain().ok


def _is_fake(value: str) -> bool:
    digits = "".join(c for c in value if c.isdigit())
    return (
        any(m in value for m in ("DEMO", "Demo", "FAKE", "FAKP"))
        or digits in TEST_CARDS
        or digits.startswith("9999")
    )


def test_every_value_is_fake_and_never_raw_in_audit(seeded):
    store, _, _ = seeded
    dump = str(store.audit.rows()) + str(store.access.rows())
    from ossdlp.store.db import connect

    with connect(store.vault.db_path) as conn:
        ids = [r[0] for r in conn.execute("SELECT id FROM vault")]
    checked = 0
    for vid in ids:
        text = store.vault.unlock(vid, "test", "check demo data is fake").text
        for f in scan(text):
            assert _is_fake(f.value), f.value
            assert f.value not in dump
            checked += 1
    assert checked >= 5


def test_fake_people_and_names_cached(seeded):
    store, _, _ = seeded
    cache = NameCache(store.audit.db_path)
    names = cache.get(["U0DEMO0001", "C0DEMOENG", "-1000000000101", "900001", "D0DEMOSELF"])
    assert names["C0DEMOENG"] == "#engineering"
    assert names["-1000000000101"] == "Ops India"
    assert names["D0DEMOSELF"] == "Your DM (notes to self)"
    assert all("(demo)" in names[k] for k in ("U0DEMO0001", "900001"))


def test_simulate_adds_a_finding(seeded):
    store, demo, _ = seeded
    before = len(store.audit.rows())
    demo.one()
    assert len(store.audit.rows()) > before


@pytest.mark.parametrize("host", ["0.0.0.0", "192.168.1.5", "example.com"])  # noqa: S104
def test_demo_refuses_non_loopback(host, capsys):
    assert run(host=host, port=8788, data=None, open_browser=False, simulate=False) == 2
    assert "localhost" in capsys.readouterr().err


def test_demo_api_no_password_and_flag(seeded):
    from ossdlp.api import ApiDeps, create_app
    from ossdlp.api.auth import AdminAuth
    from ossdlp.connectors.slack.names import SlackNames

    store, _, _ = seeded
    app = create_app(
        ApiDeps(
            store=store,
            auth=AdminAuth("x" * 16),
            demo=True,
            dist_dir=None,
            slack_status=demo_status,
            telegram_status=lambda: {
                "connected": True,
                "demo": True,
                "username": "ossdlp_demo_bot",
            },
            names=SlackNames(NameCache(store.audit.db_path), None, None),
            allowed_hosts=["testserver"],
        )
    )
    c = TestClient(app)
    health = c.get("/api/health").json()
    assert health["ok"] is True and health["demo"] is True
    rows = c.get("/api/findings", params={"range": "[0,99]"}).json()  # no login
    assert len(rows) == 40
    assert any(r["channel_name"] == "#engineering" for r in rows)
    assert any(r["channel_name"] == "Ops India" for r in rows)
    slack, telegram = c.get("/api/connectors").json()
    assert slack["demo"] and telegram["demo"]
    assert c.get("/api/stats").json()["totals"]["removed"] > 0


def test_live_api_health_is_not_demo(tmp_path):
    from ossdlp.api import ApiDeps, create_app
    from ossdlp.api.auth import AdminAuth

    store = Store.open(str(tmp_path / "x.db"), vault_key=os.urandom(32), hmac_key=os.urandom(32))
    c = TestClient(
        create_app(
            ApiDeps(
                store=store, auth=AdminAuth("x" * 16), dist_dir=None, allowed_hosts=["testserver"]
            )
        )
    )
    health = c.get("/api/health").json()
    assert health["ok"] is True and health["demo"] is False
    assert c.get("/api/findings").status_code == 401


def test_demo_in_container_allows_only_all_interfaces(monkeypatch, capsys):
    # OSSDLP_IN_CONTAINER=1 is set by the image: 0.0.0.0 inside the container is allowed
    # (Docker publishes it on the host's 127.0.0.1), any other address still is not.
    monkeypatch.setenv("OSSDLP_IN_CONTAINER", "1")
    assert run(host="192.168.1.5", port=1, data=None, open_browser=False, simulate=False) == 2
    assert "only listens on localhost" in capsys.readouterr().err


def test_demo_outside_container_refuses_all_interfaces(monkeypatch, capsys):
    monkeypatch.delenv("OSSDLP_IN_CONTAINER", raising=False)
    assert run(host="0.0.0.0", port=1, data=None, open_browser=False, simulate=False) == 2  # noqa: S104
