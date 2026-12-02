import io
import sqlite3
import threading
from datetime import timedelta

import pytest

from maskline.store import Store, VaultError
from maskline.store.audit import utcnow
from maskline.store.keys import (
    KeyConfigError,
    generate_key,
    load_hmac_key,
    load_vault_key,
)
from tests import fixtures as fx

# Keys ----------------------------------------------------------------------


def test_missing_keys_fail_closed(monkeypatch, db_path):
    monkeypatch.delenv("MASKLINE_VAULT_KEY", raising=False)
    monkeypatch.delenv("MASKLINE_HMAC_KEY", raising=False)
    with pytest.raises(KeyConfigError):
        Store.open(db_path)


def test_keys_from_env(monkeypatch, db_path):
    monkeypatch.setenv("MASKLINE_VAULT_KEY", generate_key())
    monkeypatch.setenv("MASKLINE_HMAC_KEY", generate_key())
    s = Store.open(db_path)
    vid = s.vault.put("hello", tool="test")
    assert s.vault.unlock(vid, "admin", "test").text == "hello"


@pytest.mark.parametrize("bad", ["short", "not base64 !!", ""])
def test_bad_keys_rejected(bad):
    with pytest.raises(KeyConfigError):
        load_vault_key(bad)
    with pytest.raises(KeyConfigError):
        load_hmac_key(bad)


# Vault ---------------------------------------------------------------------


def test_vault_roundtrip_and_audited_unlock(store):
    vid = store.vault.put(
        "key " + fx.AWS_KEY, tool="slack", workspace="T1", channel="C1", user="U1"
    )
    entry = store.vault.unlock(vid, actor="U_ADMIN", reason="incident 42")
    assert entry.text == "key " + fx.AWS_KEY
    assert (entry.channel, entry.user) == ("C1", "U1")
    [row] = store.audit.rows()
    assert (row["action"], row["result"], row["user"]) == ("vault_unlock", "ok", "U_ADMIN")
    assert "incident 42" in row["detail"]


def test_vault_default_expiry_is_7_days(store):
    now = utcnow()
    vid = store.vault.put("x", tool="t", now=now)
    with sqlite3.connect(store.vault.db_path) as conn:
        expires = conn.execute("SELECT expires_at FROM vault WHERE id=?", (vid,)).fetchone()[0]
    assert expires == (now + timedelta(days=7)).isoformat()


def test_unlock_requires_actor_and_reason(store):
    vid = store.vault.put("x", tool="t")
    with pytest.raises(VaultError):
        store.vault.unlock(vid, actor="", reason="r")
    with pytest.raises(VaultError):
        store.vault.unlock(vid, actor="a", reason="  ")
    results = [r["result"] for r in store.audit.rows()]
    assert results == ["denied_missing_actor_or_reason"] * 2


def test_unlock_unknown_and_expired(store):
    with pytest.raises(VaultError):
        store.vault.unlock("nope", "a", "r")
    vid = store.vault.put("x", tool="t", now=utcnow() - timedelta(days=8))
    with pytest.raises(VaultError):
        store.vault.unlock(vid, "a", "r")
    assert [r["result"] for r in store.audit.rows()] == ["not_found", "expired"]


def test_purge_expired(store):
    old = store.vault.put("old", tool="t", now=utcnow() - timedelta(days=8))
    fresh = store.vault.put("fresh", tool="t")
    assert store.vault.purge_expired() == 1
    assert store.vault.count() == 1
    with pytest.raises(VaultError):
        store.vault.unlock(old, "a", "r")
    assert store.vault.unlock(fresh, "a", "r").text == "fresh"
    assert any(r["action"] == "vault_purge" for r in store.audit.rows())


def test_wrong_key_cannot_decrypt(store, db_path):
    vid = store.vault.put("secret", tool="t")
    other = Store.open(db_path, vault_key=b"\x01" * 32, hmac_key=b"\x02" * 32)
    with pytest.raises(VaultError):
        other.vault.unlock(vid, "a", "r")


def test_raw_values_never_on_disk(store, db_path):
    store.vault.put("aws " + fx.AWS_KEY, tool="slack")
    store.audit.record(
        tool="slack",
        action="remove",
        result="ok",
        entity_type="aws_access_key_id",
        masked_snippet="AKIA************WXYZ",
        raw_value=fx.AWS_KEY,
    )
    raw = b""
    for suffix in ("", "-wal", "-shm"):
        try:
            with open(db_path + suffix, "rb") as fh:
                raw += fh.read()
        except FileNotFoundError:
            pass
    assert raw
    assert fx.AWS_KEY.encode() not in raw
    assert fx.AWS_KEY[4:16].encode() not in raw


# Audit ---------------------------------------------------------------------


def test_fingerprint_is_keyed(store, db_path):
    other = Store.open(db_path + "2", vault_key=b"\x01" * 32, hmac_key=b"\x02" * 32)
    assert store.audit.fingerprint("x") == store.audit.fingerprint("x")
    assert store.audit.fingerprint("x") != other.audit.fingerprint("x")


def test_audit_is_append_only(store, db_path):
    store.audit.record(tool="t", action="a", result="r")
    with sqlite3.connect(db_path) as conn:
        with pytest.raises(sqlite3.DatabaseError, match="append-only"):
            conn.execute("UPDATE audit SET result='x'")
        with pytest.raises(sqlite3.DatabaseError, match="append-only"):
            conn.execute("DELETE FROM audit")


def test_hash_chain_verifies_and_detects_tampering(store, db_path):
    for i in range(5):
        store.audit.record(tool="t", action="a", result=str(i))
    status = store.audit.verify_chain()
    assert status.ok and status.rows == 5
    with sqlite3.connect(db_path) as conn:
        conn.execute("DROP TRIGGER audit_no_update")
        conn.execute("UPDATE audit SET result='forged' WHERE id=3")
    status = store.audit.verify_chain()
    assert not status.ok
    assert status.first_bad_id == 3


def test_hash_chain_survives_concurrent_writers(store):
    def write(n):
        for i in range(20):
            store.audit.record(tool="t", action="a", result=f"{n}-{i}")

    threads = [threading.Thread(target=write, args=(n,)) for n in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    status = store.audit.verify_chain()
    assert status.ok and status.rows == 100


def test_export_csv(store):
    store.audit.record(
        tool="slack",
        action="remove",
        result="ok",
        entity_type="pan",
        masked_snippet="XXXXXX234F",
        raw_value="ABCPE1234F",
    )
    buf = io.StringIO()
    assert store.audit.export_csv(buf) == 1
    lines = buf.getvalue().splitlines()
    assert lines[0].startswith("id,ts,tool,workspace,channel,user,entity_type,action,result")
    assert "XXXXXX234F" in lines[1]
    assert "ABCPE1234F" not in buf.getvalue()
