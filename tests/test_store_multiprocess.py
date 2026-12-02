"""Several containers (admin, slack, telegram) write one SQLite file on a shared volume.

Separate processes, not threads: each opens the store itself on a fresh file, which also
covers the schema creation and WAL switch race. Before the fix in db.py this failed about
one run in five with "database is locked" from PRAGMA journal_mode=WAL.
"""

import multiprocessing as mp
import os
import sqlite3

from ossdlp.store import Store

WRITERS = 4
ROWS_EACH = 25


def _writer(db_path: str, n: int, vault_key: bytes, hmac_key: bytes) -> None:
    # Each process opens the store itself, like one container per connector does, so the
    # schema creation race on a fresh file is covered too.
    store = Store.open(db_path, vault_key=vault_key, hmac_key=hmac_key)
    for i in range(ROWS_EACH):
        store.audit.record(tool=f"p{n}", action="alert", result="ok", detail=str(i))
        store.access.record(action="unlock", result="ok", actor=f"p{n}", target=str(i))
        store.vault.put(
            "secret text", tool=f"p{n}", workspace="T", channel="C", message_ts=str(i), user="U"
        )


def test_several_processes_write_one_db_without_locks_or_chain_breaks(tmp_path):
    db = str(tmp_path / "shared.db")
    vk, hk = os.urandom(32), os.urandom(32)
    ctx = mp.get_context("spawn")
    procs = [ctx.Process(target=_writer, args=(db, n, vk, hk)) for n in range(WRITERS)]
    for p in procs:
        p.start()
    for p in procs:
        p.join(120)
    assert [p.exitcode for p in procs] == [0] * WRITERS

    store = Store.open(db, vault_key=vk, hmac_key=hk)
    audit = store.audit.verify_chain()
    access = store.access.verify_chain()
    assert audit.ok and audit.rows == WRITERS * ROWS_EACH
    # vault.put writes no access row; only our explicit records are there.
    assert access.ok and access.rows == WRITERS * ROWS_EACH
    with sqlite3.connect(db) as conn:
        assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        assert conn.execute("SELECT COUNT(*) FROM vault").fetchone()[0] == WRITERS * ROWS_EACH
