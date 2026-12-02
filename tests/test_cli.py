import json

from ossdlp.cli import main
from ossdlp.store import Store
from ossdlp.store.audit import utcnow
from ossdlp.store.keys import generate_key
from tests import fixtures as fx


def test_scan_prints_masked_only(capsys):
    assert main(["scan", f"key {fx.AWS_KEY} pan ABCPE1234F"]) == 0
    out = capsys.readouterr().out
    assert "aws_access_key_id" in out and "AKIA************WXYZ" in out
    assert "pan" in out and "XXXXXX234F" in out
    assert fx.AWS_KEY not in out and "ABCPE1234F" not in out


def test_scan_json_and_clean(capsys):
    main(["scan", "--json", fx.GITHUB_PAT])
    [f] = json.loads(capsys.readouterr().out)
    assert f["entity_type"] == "github_token" and f["confidence"] == "high"
    main(["scan", "nothing here"])
    assert "no findings" in capsys.readouterr().out


def test_scan_stdin(monkeypatch, capsys):
    import io

    monkeypatch.setattr("sys.stdin", io.StringIO(fx.STRIPE_LIVE))
    main(["scan", "-"])
    assert "stripe_key" in capsys.readouterr().out


def test_audit_and_vault_commands(monkeypatch, tmp_path, capsys):
    db = str(tmp_path / "x.db")
    vk, hk = generate_key(), generate_key()
    monkeypatch.setenv("OSSDLP_VAULT_KEY", vk)
    monkeypatch.setenv("OSSDLP_HMAC_KEY", hk)
    store = Store.open(db)
    from datetime import timedelta

    store.vault.put("old", tool="t", now=utcnow() - timedelta(days=9))
    keep = store.vault.put("keep me", tool="t")

    assert main(["--db", db, "vault", "purge"]) == 0
    assert "purged 1" in capsys.readouterr().out

    assert main(["--db", db, "vault", "unlock", keep, "--actor", "me", "--reason", "test"]) == 0
    assert "keep me" in capsys.readouterr().out

    out_file = tmp_path / "audit.csv"
    assert main(["--db", db, "audit", "export", "--out", str(out_file)]) == 0
    text = out_file.read_text()
    assert "vault_purge" not in text and "vault_unlock" not in text  # detections only

    access_file = tmp_path / "access.csv"
    assert main(["--db", db, "access", "export", "--out", str(access_file)]) == 0
    access = access_file.read_text()
    assert "vault_purge" in access and "vault_unlock" in access and "test" in access
    assert main(["--db", db, "access", "verify"]) == 0
    assert "access log chain ok" in capsys.readouterr().out

    assert main(["--db", db, "audit", "verify"]) == 0
    assert "chain ok" in capsys.readouterr().out


def test_missing_keys_exit_2(monkeypatch, tmp_path, capsys):
    monkeypatch.delenv("OSSDLP_VAULT_KEY", raising=False)
    monkeypatch.delenv("OSSDLP_HMAC_KEY", raising=False)
    assert main(["--db", str(tmp_path / "y.db"), "vault", "purge"]) == 2
    assert "is not set" in capsys.readouterr().err


def test_keygen(capsys):
    main(["keygen"])
    out = capsys.readouterr().out
    assert out.startswith("OSSDLP_VAULT_KEY=") and "OSSDLP_HMAC_KEY=" in out
