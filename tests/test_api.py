import json

import pytest
from fastapi.testclient import TestClient

from ossdlp.api import ApiDeps, create_app
from ossdlp.api.auth import AdminAuth
from ossdlp.connectors.slack import SlackConfig, SlackGuard
from tests import fixtures as fx
from tests.fakes import FakeSlackClient

PASSWORD = "correct-horse-battery"


@pytest.fixture
def populated(store):
    """A store with two removals (one with two findings), one alert and a login row."""
    guard = SlackGuard(
        SlackConfig.from_dict({"admin_channel": "CADMIN"}),
        store,
        FakeSlackClient(),
        bot_user_id="UBOT",
        workspace="T1",
    )
    r1 = guard.handle_event(
        {"type": "message", "channel": "CENG", "user": "UASHA", "ts": "1.1",
         "text": f"key {fx.AWS_KEY} pan ABCPE1234F"}
    )  # fmt: skip
    r2 = guard.handle_event(
        {"type": "message", "channel": "COPS", "user": "URAVI", "ts": "1.2", "text": fx.GITHUB_PAT}
    )
    guard.handle_event(
        {"type": "message", "channel": "CENG", "user": "UMEERA", "ts": "1.3",
         "text": f"ref {fx.aadhaar()}"}
    )  # fmt: skip
    return store, r1.vault_id, r2.vault_id


@pytest.fixture
def restored():
    return []


@pytest.fixture
def client(populated, restored):
    store, _, _ = populated

    def fake_restore(vault_id, actor, reason):
        store.vault.unlock(vault_id, actor, reason, tool="slack")
        restored.append((vault_id, actor, reason))
        return "restored", "sent privately to author"

    app = create_app(
        ApiDeps(
            store=store,
            auth=AdminAuth(PASSWORD),
            dist_dir=None,
            slack_status=lambda: {
                "connected": True,
                "bot": {
                    "ok": True,
                    "user_id": "UBOT",
                    "team_id": "T1",
                    "team": "Acme",
                    "granted_scopes": ["chat:write"],
                },
                "admin": {"ok": True, "user_id": "UADMIN", "granted_scopes": ["chat:write"]},
            },  # fmt: skip
            restore=fake_restore,
            allowed_hosts=["testserver", "127.0.0.1"],
        )
    )
    return TestClient(app)


def login(client) -> str:
    r = client.post("/api/auth/login", json={"password": PASSWORD})
    assert r.status_code == 200
    return r.json()["csrf"]


# Auth ----------------------------------------------------------------------

PROTECTED = [
    ("get", "/api/audit"),
    ("get", "/api/findings"),
    ("get", "/api/vault"),
    ("get", "/api/audit/verify"),
    ("get", "/api/audit/export.csv"),
    ("get", "/api/connectors"),
    ("get", "/api/config"),
    ("get", "/api/stats"),
    ("get", "/api/auth/me"),
    ("post", "/api/vault/x/unlock"),
    ("post", "/api/vault/x/restore"),
]


@pytest.mark.parametrize(("method", "path"), PROTECTED)
def test_every_api_route_needs_login(client, method, path):
    r = getattr(client, method)(path, **({"json": {"reason": "abc"}} if method == "post" else {}))
    assert r.status_code == 401


def test_wrong_password_goes_to_access_log_not_audit(client, populated):
    store = populated[0]
    audit_before = len(store.audit.rows())
    assert client.post("/api/auth/login", json={"password": "nope"}).status_code == 401
    [row] = store.access.rows()
    assert (row["action"], row["result"], row["actor"]) == ("admin_login", "failed", "testclient")
    assert len(store.audit.rows()) == audit_before


def test_successful_login_is_not_recorded(client, populated):
    store = populated[0]
    audit_before = len(store.audit.rows())
    login(client)
    assert store.access.rows() == []
    assert len(store.audit.rows()) == audit_before


def test_lockout_after_five_failures_logged_once(client, populated):
    store = populated[0]
    for _ in range(5):
        client.post("/api/auth/login", json={"password": "nope"})
    r = client.post("/api/auth/login", json={"password": PASSWORD})
    assert r.status_code == 429
    actions = [x["action"] for x in store.access.rows()]
    assert actions.count("admin_login") == 5 and actions.count("admin_lockout") == 1


def test_session_cookie_flags(client):
    r = client.post("/api/auth/login", json={"password": PASSWORD})
    cookies = r.headers.get_list("set-cookie")
    session = next(c for c in cookies if c.startswith("ossdlp_session="))
    assert "HttpOnly" in session and "SameSite=strict" in session
    csrf = next(c for c in cookies if c.startswith("ossdlp_csrf="))
    assert "HttpOnly" not in csrf


def test_post_without_csrf_header_refused(client, populated):
    _, vid, _ = populated
    login(client)
    r = client.post(f"/api/vault/{vid}/unlock", json={"reason": "check it"})
    assert r.status_code == 403
    r = client.post(
        f"/api/vault/{vid}/unlock", json={"reason": "check it"}, headers={"X-CSRF-Token": "bad"}
    )
    assert r.status_code == 403


def test_logout_ends_session(client):
    csrf = login(client)
    assert client.get("/api/auth/me").status_code == 200
    client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf})
    assert client.get("/api/auth/me").status_code == 401


def test_unknown_host_refused(populated):
    store = populated[0]
    app = create_app(ApiDeps(store=store, auth=AdminAuth(PASSWORD), dist_dir=None))
    r = TestClient(app, base_url="http://evil.example").get("/healthz")
    assert r.status_code == 400


def test_short_password_rejected():
    with pytest.raises(ValueError):
        AdminAuth("short")


# Lists and pagination -------------------------------------------------------


def test_findings_pagination_headers(client):
    login(client)
    r = client.get("/api/findings", params={"range": "[0,1]", "sort": '["id","ASC"]'})
    assert r.status_code == 200
    assert r.headers["Content-Range"] == "findings 0-1/4"
    assert r.headers["X-Total-Count"] == "4"
    data = r.json()
    assert len(data) == 2 and data[0]["id"] < data[1]["id"]
    r = client.get("/api/findings", params={"range": "[2,9]"})
    assert r.headers["Content-Range"] == "findings 2-3/4"


def test_findings_filters(client):
    login(client)
    f = lambda d: {"filter": json.dumps(d)}  # noqa: E731
    assert len(client.get("/api/findings", params=f({"entity_type": "pan"})).json()) == 1
    assert len(client.get("/api/findings", params=f({"channel": "CENG"})).json()) == 3
    assert len(client.get("/api/findings", params=f({"action": "alert"})).json()) == 1
    assert len(client.get("/api/findings", params=f({"date_gte": "2000-01-01"})).json()) == 4
    assert client.get("/api/findings", params=f({"date_lte": "2000-01-01"})).json() == []
    assert len(client.get("/api/findings", params=f({"q": "AKIA"})).json()) == 1


def test_audit_log_is_detections_only_and_hides_legacy_rows(client, populated):
    store = populated[0]
    # Rows written by older versions into the audit table stay in the chain but are hidden.
    for action in ("admin_login", "vault_unlock", "restore", "vault_purge"):
        store.audit.record(tool="admin", action=action, result="ok", user="dashboard-admin")
    login(client)
    rows = client.get("/api/audit", params={"range": "[0,99]"}).json()
    assert {r["action"] for r in rows} == {"remove", "alert"}
    assert client.get("/api/audit").headers["X-Total-Count"] == "4"
    csv_text = client.get("/api/audit/export.csv").text
    assert "admin_login" not in csv_text and "vault_purge" not in csv_text
    assert client.get("/api/audit/verify").json() == {"ok": True, "rows": 8, "first_bad_id": None}
    legacy = store.audit.rows()[-1]["id"]
    assert client.get(f"/api/audit/{legacy}").status_code == 404
    s = client.get("/api/stats").json()
    assert all(r["action"] in ("remove", "alert") for r in s["latest"])


def test_sort_field_cannot_inject_sql(client):
    login(client)
    r = client.get("/api/audit", params={"sort": '["id; DROP TABLE audit","ASC"]'})
    assert r.status_code == 200


def test_bad_params_400(client):
    login(client)
    assert client.get("/api/audit", params={"range": "nope"}).status_code == 400
    assert client.get("/api/audit", params={"filter": "[1]"}).status_code == 400


def test_get_one_and_404(client):
    login(client)
    row = client.get("/api/findings", params={"range": "[0,0]"}).json()[0]
    assert client.get(f"/api/findings/{row['id']}").json()["id"] == row["id"]
    assert client.get("/api/findings/99999").status_code == 404
    assert client.get("/api/nope").status_code == 404


# Vault -----------------------------------------------------------------------


def test_vault_list_never_leaks_ciphertext_or_plaintext(client, populated):
    login(client)
    r = client.get("/api/vault")
    assert r.status_code == 200
    body = r.text
    rows = r.json()
    assert len(rows) == 2
    assert all("ciphertext" not in row and "text" not in row for row in rows)
    for raw in (fx.AWS_KEY, "ABCPE1234F", fx.GITHUB_PAT, "key "):
        assert raw not in body
    row = next(x for x in rows if x["id"] == populated[1])
    assert row["entity_types"] == ["aws_access_key_id", "pan"]
    assert set(row) == {
        "id", "created_at", "expires_at", "tool", "workspace", "channel", "message_ts",
        "user", "entity_types", "user_name", "channel_name", "workspace_name",
    }  # fmt: skip
    one = client.get(f"/api/vault/{populated[1]}")
    assert fx.AWS_KEY not in one.text and "ciphertext" not in one.json()


def test_unlock_requires_reason_returns_text_once_and_audits(client, populated):
    store, vid, _ = populated
    csrf = login(client)
    h = {"X-CSRF-Token": csrf}
    assert client.post(f"/api/vault/{vid}/unlock", json={}, headers=h).status_code == 422
    assert (
        client.post(f"/api/vault/{vid}/unlock", json={"reason": ""}, headers=h).status_code == 422
    )
    r = client.post(f"/api/vault/{vid}/unlock", json={"reason": "incident 7"}, headers=h)
    assert r.status_code == 200
    assert r.json()["text"] == f"key {fx.AWS_KEY} pan ABCPE1234F"
    assert "no-store" in r.headers["Cache-Control"]
    last = store.access.rows()[-1]
    assert (last["action"], last["actor"]) == ("vault_unlock", "dashboard-admin")
    assert last["reason"] == "incident 7" and last["tool"] == "admin"
    assert all(r["action"] in ("remove", "alert") for r in store.audit.rows())
    assert fx.AWS_KEY not in str(store.audit.rows())
    assert store.audit.verify_chain().ok


def test_unlock_unknown_id(client):
    csrf = login(client)
    r = client.post(
        "/api/vault/nope/unlock", json={"reason": "incident 12345"}, headers={"X-CSRF-Token": csrf}
    )
    assert r.status_code == 404


def test_restore_calls_restore_and_needs_reason(client, populated, restored):
    _, vid, _ = populated
    csrf = login(client)
    h = {"X-CSRF-Token": csrf}
    assert (
        client.post(f"/api/vault/{vid}/restore", json={"reason": ""}, headers=h).status_code == 422
    )
    r = client.post(f"/api/vault/{vid}/restore", json={"reason": "false positive"}, headers=h)
    assert r.status_code == 200 and r.json()["result"] == "restored"
    assert restored == [(vid, "dashboard-admin", "false positive")]
    assert fx.AWS_KEY not in r.text


# Other screens ----------------------------------------------------------------


def test_verify_and_export(client):
    login(client)
    assert client.get("/api/audit/verify").json()["ok"] is True
    r = client.get("/api/audit/export.csv")
    assert r.headers["content-type"].startswith("text/csv")
    lines = r.text.strip().splitlines()
    assert lines[0].startswith("id,ts,tool")
    assert len(lines) >= 5
    assert fx.AWS_KEY not in r.text
    pan_only = client.get("/api/audit/export.csv", params={"filter": '{"entity_type":"pan"}'})
    assert len(pan_only.text.strip().splitlines()) == 2


def test_connectors(client):
    login(client)
    r = client.get("/api/connectors")
    assert r.headers["Content-Range"] == "connectors 0-1/2"
    slack, telegram = r.json()
    assert telegram["id"] == "telegram" and telegram["connected"] is False  # no token in tests
    assert "TELEGRAM_BOT_TOKEN" in telegram["errors"][0]
    assert slack["connected"] is True
    assert (slack["bot_user_id"], slack["admin_user_id"]) == ("UBOT", "UADMIN")
    assert "im:history" in slack["manifest_scopes"]["user"]
    assert "message.im" in slack["events"]["user"]
    assert slack["capabilities"]["act"] == "delete_repost"
    assert "token" not in json.dumps(slack).lower().replace("user token", "")


def test_config_view(client, tmp_path, monkeypatch):
    p = tmp_path / "ossdlp.yaml"
    p.write_text("mode: auto\ndms: alert\nadmin_channel: CADMIN\nchannels:\n  C1: 'off'\n")
    monkeypatch.setenv("OSSDLP_CONFIG", str(p))
    login(client)
    c = client.get("/api/config").json()
    assert (c["mode"], c["dms"], c["admin_channel"]) == ("auto", "alert", "CADMIN")
    assert c["channels"] == [{"channel": "C1", "mode": "off"}]
    assert c["editable"] is False


def test_stats(client):
    login(client)
    s = client.get("/api/stats").json()
    assert s["totals"]["removed"] == 3 and s["totals"]["alerted"] == 1
    assert s["totals"]["vault_entries"] == 2
    assert {e["entity_type"] for e in s["by_entity_type"]} == {
        "aws_access_key_id", "pan", "github_token", "aadhaar",
    }  # fmt: skip
    assert len(s["by_day"]) == 14 and s["by_day"][-1]["removed"] == 3
    assert s["chain"]["ok"] is True
    assert len(s["latest"]) == 4
    assert fx.AWS_KEY not in json.dumps(s)


def test_ui_not_built_message(populated):
    app = create_app(
        ApiDeps(store=populated[0], auth=AdminAuth(PASSWORD), dist_dir=None,
                allowed_hosts=["testserver"])
    )  # fmt: skip
    r = TestClient(app).get("/")
    assert r.status_code == 503 and "npm run build" in r.text


def test_ui_served_when_built(populated, tmp_path):
    (tmp_path / "index.html").write_text("<html>admin</html>")
    app = create_app(
        ApiDeps(store=populated[0], auth=AdminAuth(PASSWORD), dist_dir=tmp_path,
                allowed_hosts=["testserver"])
    )  # fmt: skip
    c = TestClient(app)
    assert "admin" in c.get("/").text
    assert c.get("/api/audit").status_code == 401  # API still wins over static files
    assert c.get("/").headers["X-Frame-Options"] == "DENY"


# Access log -------------------------------------------------------------------


def test_access_log_endpoints(client, populated):
    _, vid, _ = populated
    client.post("/api/auth/login", json={"password": "nope"})
    csrf = login(client)
    h = {"X-CSRF-Token": csrf}
    client.post(f"/api/vault/{vid}/unlock", json={"reason": "incident 9"}, headers=h)
    client.post(f"/api/vault/{vid}/restore", json={"reason": "false alarm"}, headers=h)
    r = client.get("/api/access", params={"sort": '["id","ASC"]'})
    assert r.headers["Content-Range"].startswith("access 0-")
    # the fake restore unlocks through the vault (as the real one does), no restore row
    actions = [x["action"] for x in r.json()]
    assert actions == ["admin_login", "vault_unlock", "vault_unlock"]
    assert [x["reason"] for x in r.json()][1:] == ["incident 9", "false alarm"]
    only = client.get("/api/access", params={"filter": '{"action":"admin_login"}'}).json()
    assert [x["action"] for x in only] == ["admin_login"]
    assert client.get("/api/access/verify").json()["ok"] is True
    exp = client.get("/api/access/export.csv")
    assert exp.headers["content-type"].startswith("text/csv") and "incident 9" in exp.text
    assert fx.AWS_KEY not in r.text + exp.text
    assert client.get("/api/access/99999").status_code == 404


def test_access_log_needs_login(client):
    for path in ("/api/access", "/api/access/verify", "/api/access/export.csv"):
        assert client.get(path).status_code == 401


# Names ------------------------------------------------------------------------

USERS = {
    "UMEERA": "Meera S",
    "UASHA": "Asha Rao",
    "UADMIN": "Harshil Jani",
    "URAVI": "Ravi K",
    "UBOT": "OSS-DLP",
}
CONVS = {
    "CENG": {"name": "eng", "is_private": False},
    "COPS": {"name": "ops", "is_private": True},
    "DSELF": {"is_im": True, "user": "UADMIN"},
    "DRAVI": {"is_im": True, "user": "URAVI"},
    "GMP": {"is_mpim": True, "name": "mpdm-x"},
}


class FakeNamesClient:
    def __init__(self, fail=False):
        self.fail = fail
        self.calls = 0

    def _maybe(self):
        self.calls += 1
        if self.fail:
            raise RuntimeError("missing_scope")

    def users_info(self, *, user):
        self._maybe()
        return {"user": {"real_name": USERS.get(user, "")}}

    def conversations_info(self, *, channel):
        self._maybe()
        return {"channel": CONVS[channel]}

    def conversations_members(self, *, channel):
        self._maybe()
        return {"members": ["UADMIN", "UASHA", "URAVI"]}

    def auth_test(self):
        self._maybe()
        return {"user_id": "UADMIN", "team_id": "T1", "team": "Acme"}


def _names(store, fail=False):
    from ossdlp.connectors.slack.names import SlackNames
    from ossdlp.store.names import NameCache

    c = FakeNamesClient(fail)
    return SlackNames(NameCache(store.audit.db_path), c, c), c


def _app_with_names(store, names):
    status = {
        "connected": True,
        "bot": {"ok": True, "user_id": "UBOT"},
        "admin": {"ok": True, "user_id": "UADMIN"},
    }
    deps = ApiDeps(
        store=store,
        auth=AdminAuth(PASSWORD),
        dist_dir=None,
        names=names,
        slack_status=lambda: status,
        allowed_hosts=["testserver"],
    )
    return TestClient(create_app(deps))


def test_lists_show_names_with_ids_kept(populated):
    store = populated[0]
    names, _ = _names(store)
    c = _app_with_names(store, names)
    login(c)
    rows = c.get("/api/findings", params={"range": "[0,99]", "sort": '["id","ASC"]'}).json()
    first = rows[0]
    assert (first["user"], first["user_name"]) == ("UASHA", "Asha Rao")
    assert (first["channel"], first["channel_name"]) == ("CENG", "#eng")
    assert first["workspace_name"] == "Acme"
    assert {v["channel_name"] for v in c.get("/api/vault").json()} == {"#eng", "#ops"}
    slack = c.get("/api/connectors/slack").json()
    assert (slack["bot_user_name"], slack["admin_user_name"]) == ("OSS-DLP", "Harshil Jani")
    assert all(r["user_name"] for r in c.get("/api/stats").json()["latest"])
    assert all(r["user"].startswith("U") for r in store.audit.rows())  # table keeps ids


def test_dm_labels(populated):
    names, _ = _names(populated[0])
    assert names.conversations(["DSELF", "DRAVI", "GMP"]) == {
        "DSELF": "Your DM (notes to self)",
        "DRAVI": "DM with Ravi K",
        "GMP": "Group DM: Asha Rao, Ravi K",
    }
    assert names.annotate([{"user": "dashboard-admin"}])[0]["user_name"] == "Dashboard admin"


def test_names_are_cached(populated):
    names, client = _names(populated[0])
    names.users(["UASHA"])
    n = client.calls
    names.users(["UASHA"])
    assert client.calls == n


def test_api_failure_falls_back_to_ids(populated):
    store = populated[0]
    names, client = _names(store, fail=True)
    c = _app_with_names(store, names)
    login(c)
    r = c.get("/api/findings")
    assert r.status_code == 200
    assert all(x["user_name"] is None and x["channel_name"] is None for x in r.json())
    n = client.calls
    c.get("/api/findings")
    assert client.calls == n  # failures are remembered, no retry storm


def test_search_by_name(populated):
    store = populated[0]
    names, _ = _names(store)
    c = _app_with_names(store, names)
    login(c)
    c.get("/api/findings", params={"range": "[0,99]"})  # warms the name cache
    hits = c.get("/api/findings", params={"filter": '{"q":"Asha"}'}).json()
    assert hits and all(h["user"] == "UASHA" for h in hits)
    eng = c.get("/api/findings", params={"filter": '{"q":"#eng"}'}).json()
    assert eng and all(h["channel"] == "CENG" for h in eng)


def test_failed_lookup_retried_after_five_minutes_and_not_stored(populated, monkeypatch):
    """Scopes granted later (app reinstalled) must show up without restarting serve."""
    from ossdlp.connectors.slack import names as names_mod

    store = populated[0]
    names, client = _names(store, fail=True)
    clock = [1000.0]
    monkeypatch.setattr(names_mod.time, "monotonic", lambda: clock[0])
    assert names.conversations(["DSELF"]) == {}
    assert names.cache.get(["DSELF"]) == {}  # the failure is not written to the names table
    client.fail = False  # app reinstalled with the new scopes
    clock[0] += 299
    assert names.conversations(["DSELF"]) == {}  # still inside the 5 minute back-off
    clock[0] += 2
    assert names.conversations(["DSELF"]) == {"DSELF": "Your DM (notes to self)"}


# Telegram in the dashboard ---------------------------------------------------


def test_telegram_rows_named_filterable_and_card(store, monkeypatch):
    from ossdlp.connectors.telegram import TelegramConfig, TelegramGuard
    from tests.test_telegram import CHAT, FakeBotApi, upd

    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    g = TelegramGuard(TelegramConfig.from_dict({}), store, FakeBotApi())
    r = g.handle_update(upd(fx.AWS_KEY, first="Asha", title="Eng team"))
    app = create_app(
        ApiDeps(
            store=store,
            auth=AdminAuth(PASSWORD),
            dist_dir=None,
            slack_status=lambda: {"connected": False, "bot": {}, "admin": {}},
            telegram_status=lambda: {"connected": True, "username": "ossdlp_test_bot"},
            allowed_hosts=["testserver"],
        )
    )
    c = TestClient(app)
    csrf = login(c)
    rows = c.get("/api/findings", params={"filter": '{"tool":"telegram"}'}).json()
    assert len(rows) == 1
    assert (rows[0]["channel_name"], rows[0]["user_name"]) == ("Eng team", "Asha")
    assert c.get("/api/findings", params={"filter": '{"tool":"slack"}'}).json() == []
    tg = c.get("/api/connectors/telegram").json()
    assert tg["connected"] and tg["bot_username"] == "ossdlp_test_bot"
    assert tg["chats_seen"] == [{"id": CHAT, "title": "Eng team"}]
    assert tg["capabilities"]["act"] == "delete_notice"
    h = {"X-CSRF-Token": csrf}
    resp = c.post(f"/api/vault/{r.vault_id}/restore", json={"reason": "author asks"}, headers=h)
    assert resp.status_code == 409 and "telegram" in resp.json()["detail"]
    assert (
        c.post(
            f"/api/vault/{r.vault_id}/unlock", json={"reason": "check it 1"}, headers=h
        ).status_code
        == 200
    )
