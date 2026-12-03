"""Things the Docker deployment relies on: the unauthenticated health route, the
healthcheck command, and readable connector errors instead of tracebacks."""

import os
import sqlite3
import time

import pytest
from fastapi.testclient import TestClient

from ossdlp import __version__
from ossdlp.api import ApiDeps, create_app
from ossdlp.api.auth import AdminAuth
from ossdlp.cli import main
from ossdlp.store import Store


def test_api_health_needs_no_login_and_reports_version(store):
    app = create_app(ApiDeps(store=store, auth=AdminAuth("x" * 16), dist_dir=None))
    r = TestClient(app, base_url="http://127.0.0.1").get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True and body["version"] == __version__


def test_healthcheck_heartbeat(tmp_path, capsys):
    hb = tmp_path / "hb"
    assert main(["healthcheck", "--heartbeat", "--file", str(hb)]) == 1
    hb.write_text("1")
    assert main(["healthcheck", "--heartbeat", "--file", str(hb)]) == 0
    old = time.time() - 600
    os.utime(hb, (old, old))
    assert main(["healthcheck", "--heartbeat", "--file", str(hb), "--max-age", "120"]) == 1
    assert "old" in capsys.readouterr().err


def test_healthcheck_admin_down_is_unhealthy(capsys):
    assert main(["healthcheck", "--port", "1"]) == 1
    assert "unhealthy" in capsys.readouterr().err


def test_slack_missing_tokens_is_one_line(monkeypatch):
    for k in ("SLACK_BOT_TOKEN", "SLACK_APP_TOKEN", "SLACK_ADMIN_USER_TOKEN"):
        monkeypatch.delenv(k, raising=False)
    with pytest.raises(SystemExit) as e:
        main(["slack"])
    assert "missing environment variables: SLACK_BOT_TOKEN" in str(e.value)


def test_slack_rejected_token_is_one_line_without_the_token(monkeypatch, tmp_path):
    from slack_sdk.errors import SlackApiError

    from ossdlp.connectors.slack import app as slack_app

    monkeypatch.setenv("SLACK_BOT_TOKEN", "xoxb-dummy")
    monkeypatch.setenv("SLACK_APP_TOKEN", "xapp-dummy")
    monkeypatch.setenv("SLACK_ADMIN_USER_TOKEN", "xoxp-dummy")
    monkeypatch.setenv("OSSDLP_DB_PATH", str(tmp_path / "db.sqlite"))
    monkeypatch.setenv("OSSDLP_VAULT_KEY", "A" * 43)
    monkeypatch.setenv("OSSDLP_HMAC_KEY", "A" * 43)

    def boom(*a, **k):
        raise SlackApiError("invalid_auth", {"ok": False, "error": "invalid_auth"})

    monkeypatch.setattr(slack_app, "check_tokens", lambda env: None)
    monkeypatch.setattr(slack_app, "build", boom)
    with pytest.raises(SystemExit) as e:
        slack_app.main(None)
    msg = str(e.value)
    assert "invalid_auth" in msg and "dummy" not in msg


def test_telegram_rejected_token_is_one_line_without_the_token(monkeypatch, tmp_path):
    from ossdlp.connectors.telegram import app as tg_app
    from ossdlp.connectors.telegram.client import TelegramError

    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:dummy")
    monkeypatch.setenv("OSSDLP_DB_PATH", str(tmp_path / "db.sqlite"))
    monkeypatch.setenv("OSSDLP_VAULT_KEY", "A" * 43)
    monkeypatch.setenv("OSSDLP_HMAC_KEY", "A" * 43)

    class Api:
        def __init__(self, token):
            pass

        def get_me(self):
            raise TelegramError(401, "Unauthorized")

    monkeypatch.setattr(tg_app, "HttpBotApi", Api)
    with pytest.raises(SystemExit) as e:
        tg_app.main(None)
    msg = str(e.value)
    assert "401 Unauthorized" in msg and "dummy" not in msg


def test_config_path_that_is_a_directory_is_one_line(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:dummy")
    cfg = tmp_path / "ossdlp.yaml"
    cfg.mkdir()  # what Docker creates when the mounted file is missing
    assert main(["telegram", "--config", str(cfg)]) == 2
    assert "is a directory" in capsys.readouterr().err


@pytest.mark.parametrize(
    "argv,expected",
    [
        (
            ["/app/.venv/bin/python", "/app/.venv/bin/ossdlp", "serve", "--host", "0.0.0.0"],  # noqa: S104
            ("http", 8787),
        ),
        (["/sbin/docker-init", "--", "ossdlp", "serve", "--port", "9000"], ("http", 9000)),
        (["python", "ossdlp", "demo", "--port=8799"], ("http", 8799)),
        (["python", "ossdlp", "demo"], ("http", 8788)),
        (["python", "ossdlp", "slack"], ("heartbeat", None)),
        (["python", "ossdlp", "telegram", "--config", "/config/ossdlp.yaml"], ("heartbeat", None)),
        (["python", "ossdlp", "keygen"], ("none", None)),
    ],
)
def test_healthcheck_role_from_pid1(argv, expected):
    from ossdlp.health import role_from_cmdline

    assert role_from_cmdline(argv) == expected


def test_pid1_argv_reads_nul_separated(tmp_path):
    from ossdlp.health import pid1_argv

    f = tmp_path / "cmdline"
    f.write_bytes(b"python\0ossdlp\0slack\0")
    assert pid1_argv(str(f)) == ["python", "ossdlp", "slack"]
    assert pid1_argv(str(tmp_path / "missing")) is None


def test_slack_check_tokens_names_the_bad_token():
    from slack_sdk.errors import SlackApiError

    from ossdlp.connectors.slack.app import check_tokens

    class Client:
        def __init__(self, token):
            self.token = token

        def auth_test(self):
            if self.token == "bad-admin":
                raise SlackApiError("x", {"ok": False, "error": "invalid_auth"})

        def apps_connections_open(self, *, app_token):
            raise SlackApiError("x", {"ok": False, "error": "invalid_auth"})

    env = {"SLACK_BOT_TOKEN": "ok", "SLACK_ADMIN_USER_TOKEN": "bad-admin", "SLACK_APP_TOKEN": "a"}
    with pytest.raises(SystemExit) as e:
        check_tokens(env, client_factory=Client)
    assert "SLACK_ADMIN_USER_TOKEN: invalid_auth" in str(e.value)
    env["SLACK_ADMIN_USER_TOKEN"] = "ok"
    with pytest.raises(SystemExit) as e:
        check_tokens(env, client_factory=Client)
    assert "SLACK_APP_TOKEN: invalid_auth" in str(e.value) and "bad" not in str(e.value)


def test_backup_is_a_consistent_copy_while_wal_has_data(tmp_path, monkeypatch, capsysbinary):
    from tests.conftest import HMAC_KEY, VAULT_KEY

    db = str(tmp_path / "live.db")
    store = Store.open(db, vault_key=VAULT_KEY, hmac_key=HMAC_KEY)
    for i in range(10):
        store.audit.record(tool="t", action="alert", result="ok", detail=str(i))
    vid = store.vault.put("the original", tool="t")
    # Keep a reader open so the WAL is not checkpointed into the main file.
    hold = sqlite3.connect(db)
    hold.execute("BEGIN")
    hold.execute("SELECT COUNT(*) FROM audit").fetchone()
    out = tmp_path / "copy.db"
    assert main(["--db", db, "backup", str(out)]) == 0
    hold.close()
    copy = Store.open(str(out), vault_key=VAULT_KEY, hmac_key=HMAC_KEY)
    assert copy.audit.verify_chain().rows == 10
    assert copy.vault.unlock(vid, "t", "test").text == "the original"

    assert main(["--db", db, "backup", "-"]) == 0
    assert capsysbinary.readouterr().out.startswith(b"SQLite format 3")


def test_backup_missing_db(tmp_path, capsys):
    assert main(["--db", str(tmp_path / "none.db"), "backup", str(tmp_path / "x.db")]) == 1


def test_unreadable_config_is_one_line(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:dummy")
    cfg = tmp_path / "ossdlp.yaml"
    cfg.write_text("mode: auto\n")
    cfg.chmod(0)
    try:
        if os.access(cfg, os.R_OK):  # running as root: permissions do not apply
            pytest.skip("root can read anything")
        assert main(["telegram", "--config", str(cfg)]) == 2
        assert "permission denied" in capsys.readouterr().err
    finally:
        cfg.chmod(0o644)
