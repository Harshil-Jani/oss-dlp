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


def test_wrong_password_rejected_and_audited(client, populated):
    store = populated[0]
    assert client.post("/api/auth/login", json={"password": "nope"}).status_code == 401
    assert store.audit.rows()[-1]["action"] == "admin_login"
    assert store.audit.rows()[-1]["result"] == "failed"


def test_login_throttled_after_five_failures(client):
    for _ in range(5):
        client.post("/api/auth/login", json={"password": "nope"})
    r = client.post("/api/auth/login", json={"password": PASSWORD})
    assert r.status_code == 429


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


def test_audit_includes_non_findings(client):
    login(client)
    actions = {r["action"] for r in client.get("/api/audit", params={"range": "[0,99]"}).json()}
    assert "admin_login" in actions and "remove" in actions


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
        "user", "entity_types",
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
    last = store.audit.rows()[-1]
    assert (last["action"], last["result"], last["user"]) == (
        "vault_unlock",
        "ok",
        "dashboard-admin",
    )
    assert "incident 7" in last["detail"]
    assert fx.AWS_KEY not in str(store.audit.rows())
    assert store.audit.verify_chain().ok


def test_unlock_unknown_id(client):
    csrf = login(client)
    r = client.post(
        "/api/vault/nope/unlock", json={"reason": "abc"}, headers={"X-CSRF-Token": csrf}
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
    assert r.headers["Content-Range"] == "connectors 0-0/1"
    [slack] = r.json()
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
