import io
import sqlite3
import threading
from datetime import timedelta

import pytest

from ossdlp.store import Store, VaultError
from ossdlp.store.audit import utcnow
from ossdlp.store.keys import (
    KeyConfigError,
    generate_key,
    load_hmac_key,
    load_vault_key,
)
from tests import fixtures as fx

# Keys ----------------------------------------------------------------------


def test_missing_keys_fail_closed(monkeypatch, db_path):
    monkeypatch.delenv("OSSDLP_VAULT_KEY", raising=False)
    monkeypatch.delenv("OSSDLP_HMAC_KEY", raising=False)
    with pytest.raises(KeyConfigError):
        Store.open(db_path)


def test_keys_from_env(monkeypatch, db_path):
    monkeypatch.setenv("OSSDLP_VAULT_KEY", generate_key())
    monkeypatch.setenv("OSSDLP_HMAC_KEY", generate_key())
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
    [row] = store.access.rows()
    assert (row["action"], row["result"], row["actor"]) == ("vault_unlock", "ok", "U_ADMIN")
    assert row["reason"] == "incident 42" and row["target"] == f"vault:{vid}"
    assert store.audit.rows() == []  # detections only in the audit log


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
    results = [r["result"] for r in store.access.rows()]
    assert results == ["denied_missing_actor_or_reason"] * 2


def test_unlock_unknown_and_expired(store):
    with pytest.raises(VaultError):
        store.vault.unlock("nope", "a", "r")
    vid = store.vault.put("x", tool="t", now=utcnow() - timedelta(days=8))
    with pytest.raises(VaultError):
        store.vault.unlock(vid, "a", "r")
    assert [r["result"] for r in store.access.rows()] == ["not_found", "expired"]


def test_purge_expired(store):
    old = store.vault.put("old", tool="t", now=utcnow() - timedelta(days=8))
    fresh = store.vault.put("fresh", tool="t")
    assert store.vault.purge_expired() == 1
    assert store.vault.count() == 1
    with pytest.raises(VaultError):
        store.vault.unlock(old, "a", "r")
    assert store.vault.unlock(fresh, "a", "r").text == "fresh"
    purge = [r for r in store.access.rows() if r["action"] == "vault_purge"]
    assert purge and purge[0]["actor"] == "system"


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


def test_each_row_carries_schema_version_in_hash(store, db_path):
    store.audit.record(tool="t", action="a", result="r", attrs={"b": 2, "a": 1})
    [row] = store.audit.rows()
    assert row["schema_version"] == 1
    assert row["attrs"] == '{"a":1,"b":2}'
    assert store.audit.verify_chain().ok
    # Changing the version of a row breaks the chain, because the version is hashed.
    with sqlite3.connect(db_path) as conn:
        conn.execute("DROP TRIGGER audit_no_update")
        conn.execute("UPDATE audit SET schema_version=2 WHERE id=1")
    assert store.audit.verify_chain().first_bad_id == 1


def test_tampered_attrs_detected(store, db_path):
    store.audit.record(tool="t", action="a", result="r", attrs={"policy": "v1"})
    store.audit.record(tool="t", action="a", result="r")
    with sqlite3.connect(db_path) as conn:
        conn.execute("DROP TRIGGER audit_no_update")
        conn.execute("""UPDATE audit SET attrs='{"policy":"v2"}' WHERE id=1""")
    assert store.audit.verify_chain().first_bad_id == 1


def test_future_version_rows_verify_with_their_own_hasher(store, db_path, monkeypatch):
    """Simulates a later release adding schema v2: old v1 rows still verify."""
    from ossdlp.store import audit as audit_mod

    store.audit.record(tool="t", action="old", result="r")

    def hash_v2(prev, values, attrs):
        return audit_mod._hash_v1(prev, values, attrs)[::-1]

    monkeypatch.setitem(audit_mod._HASHERS, 2, hash_v2)
    monkeypatch.setattr(audit_mod, "SCHEMA_VERSION", 2)
    store.audit.record(tool="t", action="new", result="r")
    rows = store.audit.rows()
    assert [r["schema_version"] for r in rows] == [1, 2]
    status = store.audit.verify_chain()
    assert status.ok and status.rows == 2


# Access log -------------------------------------------------------------------


def test_access_log_chain_append_only_and_tamper(store, db_path):
    for i in range(3):
        store.access.record(action="admin_login", result="failed", actor=f"10.0.0.{i}")
    assert store.access.verify_chain().ok
    with sqlite3.connect(db_path) as conn:
        with pytest.raises(sqlite3.DatabaseError, match="append-only"):
            conn.execute("DELETE FROM access_log")
        conn.execute("DROP TRIGGER access_log_no_update")
        conn.execute("UPDATE access_log SET actor='x' WHERE id=2")
    assert store.access.verify_chain().first_bad_id == 2


def test_access_and_audit_chains_are_independent(store):
    store.audit.record(tool="slack", action="remove", result="ok")
    store.access.record(action="vault_unlock", result="ok", actor="a", reason="r")
    store.audit.record(tool="slack", action="alert", result="ok")
    assert store.audit.verify_chain().rows == 2 and store.audit.verify_chain().ok
    assert store.access.verify_chain().rows == 1 and store.access.verify_chain().ok


def test_access_export_csv(store):
    store.access.record(action="restore", result="ok", actor="me", reason="false positive")
    buf = io.StringIO()
    assert store.access.export_csv(buf) == 1
    assert buf.getvalue().startswith("id,ts,tool,actor,action,result,target,reason")
