"""Overview, facets, connector activity, demo flags and reason rules for the admin UI v2."""

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from ossdlp.api import ApiDeps, create_app
from ossdlp.api.auth import AdminAuth
from ossdlp.demo import frozen_at

PASSWORD = "correct-horse-battery"
IST = ZoneInfo("Asia/Kolkata")


def _app(store, **kw):
    deps = {
        "store": store,
        "auth": AdminAuth(PASSWORD),
        "dist_dir": None,
        "slack_status": lambda: {"connected": True, "bot": {"ok": True}, "admin": {"ok": True}},
        "telegram_status": lambda: {"connected": True, "username": "bot"},
        "allowed_hosts": ["testserver"],
        "help_url": None,
    }
    deps.update(kw)
    c = TestClient(create_app(ApiDeps(**deps)))
    if not kw.get("demo"):
        r = c.post("/api/auth/login", json={"password": PASSWORD})
        c.headers["X-CSRF-Token"] = r.json()["csrf"]
    return c


def _row(store, when, *, tool="slack", action="remove", result="ok", entity="pan"):
    with frozen_at(when):
        store.audit.record(
            tool=tool, action=action, result=result, channel="C1", user="U1",
            entity_type=entity, masked_snippet="XXXX",
        )  # fmt: skip


@pytest.fixture
def seeded(store):
    now = datetime.now(UTC)
    # In the 14-day period: 3 Slack (2 removed, 1 failed delete), 2 Telegram (alerts).
    _row(store, now, entity="pan")
    _row(store, now - timedelta(days=1), entity="aws_access_key_id")
    _row(store, now - timedelta(days=2), result="delete_failed", entity="pan")
    _row(store, now, tool="telegram", action="alert", entity="aadhaar")
    _row(store, now - timedelta(days=3), tool="telegram", action="alert", entity="pan")
    # Previous 14 days: 1 removal. Older than that: ignored.
    _row(store, now - timedelta(days=20), entity="jwt")
    _row(store, now - timedelta(days=40), entity="jwt")
    # Rows from before the access log existed must never count as findings.
    with frozen_at(now):
        store.audit.record(tool="admin", action="vault_unlock", result="ok", user="x")
    return store


def test_stats_totals_add_up_across_every_split(seeded):
    s = _app(seeded).get("/api/stats").json()
    t = s["totals"]
    assert (t["findings"], t["removed"], t["alerted"], t["failed"]) == (5, 2, 2, 1)
    assert t["findings"] == t["removed"] + t["alerted"] + t["failed"]
    assert sum(x["count"] for x in s["by_tool"]) == t["findings"]
    assert sum(d["slack"] + d["telegram"] + d["other"] for d in s["by_day"]) == t["findings"]
    assert sum(e["count"] for e in s["by_entity_type"]) == t["findings"]
    slack = next(x for x in s["by_tool"] if x["tool"] == "slack")
    assert (slack["count"], slack["removed"], slack["failed"]) == (3, 2, 1)
    assert s["tz"] == "Asia/Kolkata" and s["days"] == 14 and len(s["by_day"]) == 14


def test_stats_previous_period_and_days(seeded):
    c = _app(seeded)
    s = c.get("/api/stats").json()
    assert s["previous"] == {"findings": 1, "removed": 1, "alerted": 0, "failed": 0}
    # jwt is only in the previous period, so it is not in "what leaked" for 14 days
    assert "jwt" not in {e["entity_type"] for e in s["by_entity_type"]}
    s90 = c.get("/api/stats", params={"days": 90}).json()
    assert s90["totals"]["findings"] == 7 and len(s90["by_day"]) == 90
    assert c.get("/api/stats", params={"days": 500}).json()["days"] == 90
    s1 = c.get("/api/stats", params={"days": 1}).json()
    assert len(s1["by_day"]) == 1


def test_stats_buckets_days_in_ist(store):
    # 20:00 UTC is 01:30 IST the next day: the bar must land on the IST date.
    today_ist = datetime.now(IST).date()
    yesterday_utc_evening = datetime.combine(
        today_ist - timedelta(days=1), datetime.min.time(), UTC
    ) + timedelta(hours=20)
    _row(store, yesterday_utc_evening)
    s = _app(store).get("/api/stats").json()
    by_day = {d["day"]: d for d in s["by_day"]}
    assert by_day[today_ist.isoformat()]["slack"] == 1
    assert by_day[(today_ist - timedelta(days=1)).isoformat()]["slack"] == 0


def test_stats_latest_has_tool(seeded):
    latest = _app(seeded).get("/api/stats").json()["latest"]
    assert latest and all(r["tool"] in ("slack", "telegram") for r in latest)


def test_facets_count_types_and_tools_honouring_other_filters(seeded):
    c = _app(seeded)
    f = c.get("/api/findings/facets").json()
    assert f["entity_type"]["pan"] == 3 and f["entity_type"]["jwt"] == 2
    assert f["tool"] == {"slack": 5, "telegram": 2}
    tg = c.get("/api/findings/facets", params={"filter": '{"tool":"telegram"}'}).json()
    assert tg["entity_type"] == {"aadhaar": 1, "pan": 1}
    assert tg["tool"] == {"slack": 5, "telegram": 2}  # its own filter is ignored
    pan = c.get("/api/audit/facets", params={"filter": '{"entity_type":"pan"}'}).json()
    assert pan["tool"] == {"slack": 2, "telegram": 1}
    assert c.get("/api/findings/facets", params={"filter": "[1]"}).status_code == 400


def test_facets_need_login(seeded):
    c = TestClient(
        create_app(
            ApiDeps(
                store=seeded,
                auth=AdminAuth(PASSWORD),
                dist_dir=None,
                allowed_hosts=["testserver"],
                slack_status=lambda: {},
                telegram_status=lambda: {},
            )  # fmt: skip
        )
    )
    assert c.get("/api/findings/facets").status_code == 401
    assert c.get("/api/audit/facets").status_code == 401


def test_connectors_carry_last_event_and_count(seeded):
    slack, tg = _app(seeded).get("/api/connectors").json()
    assert slack["findings_count"] == 5 and tg["findings_count"] == 2
    assert slack["last_event_at"] >= tg["last_event_at"][:10]


def test_connector_without_findings(store):
    slack, tg = _app(store).get("/api/connectors").json()
    assert slack["findings_count"] == 0 and slack["last_event_at"] is None


def test_me_reports_demo_version_and_help(store):
    me = _app(store, help_url="https://wa.me/910000000000").get("/api/auth/me").json()
    assert me["demo"] is False and me["version"] and me["help_url"].startswith("https://wa.me/")
    assert _app(store, demo=True).get("/api/auth/me").json()["demo"] is True


def test_demo_csv_exports_start_with_marker(seeded):
    demo = _app(seeded, demo=True)
    for path in ("/api/audit/export.csv", "/api/access/export.csv"):
        assert demo.get(path).text.startswith("# DEMO DATA\n")
    live = _app(seeded)
    assert not live.get("/api/audit/export.csv").text.startswith("#")


def test_reason_needs_ten_characters_and_unlock_returns_access_id(store):
    from ossdlp.connectors.slack import SlackConfig, SlackGuard
    from tests import fixtures as fx
    from tests.fakes import FakeSlackClient

    guard = SlackGuard(
        SlackConfig.from_dict({}), store, FakeSlackClient(), bot_user_id="UBOT", workspace="T1"
    )
    r = guard.handle_event(
        {"type": "message", "channel": "CENG", "user": "UASHA", "ts": "1.1", "text": fx.AWS_KEY}
    )
    c = _app(store)
    short = c.post(f"/api/vault/{r.vault_id}/unlock", json={"reason": "123456789"})
    assert short.status_code == 422
    ok = c.post(f"/api/vault/{r.vault_id}/unlock", json={"reason": "1234567890"})
    assert ok.status_code == 200
    last = store.access.rows()[-1]
    assert ok.json()["access_id"] == last["id"] and last["action"] == "vault_unlock"


def test_connectors_report_mode_from_config(store, tmp_path):
    cfg = tmp_path / "ossdlp.yaml"
    cfg.write_text("mode: alert\ntelegram:\n  mode: auto\n")
    slack, tg = _app(store, config_path=str(cfg)).get("/api/connectors").json()
    assert (slack["mode"], tg["mode"]) == ("alert", "auto")
