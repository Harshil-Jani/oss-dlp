"""The admin API under a burst of concurrent browser-like requests.

Runs a real uvicorn server (FastAPI's threadpool, 40 workers) and fires 200 requests at
once, reads plus vault unlocks (writes). The old code opened and closed a SQLite connection
for every DB call; under such bursts that churn hung inside SQLite's open/close on a
developer machine (conda Python 3.12 + SQLite 3.51.1, database under ~/Desktop). That
exact environment is not reproduced here: this test proves no hang and no errors under the
burst, and that connections are reused per thread instead of opened per call.
"""

import os
import socket
import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor, wait

import httpx
import pytest
import uvicorn

from ossdlp.api import ApiDeps, create_app
from ossdlp.api.auth import AdminAuth
from ossdlp.connectors.slack.names import SlackNames
from ossdlp.demo import Demo, demo_status
from ossdlp.store import Store
from ossdlp.store import db as dbmod
from ossdlp.store.names import NameCache

PATHS = [
    "/api/stats", "/api/audit/verify", "/api/vault", "/api/connectors", "/api/findings",
    "/api/audit", "/api/access", "/api/access/verify", "/api/config",
]  # fmt: skip


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def server(tmp_path, monkeypatch):
    opened = []
    real_connect = sqlite3.connect

    def counting_connect(*a, **k):
        opened.append(threading.get_ident())
        return real_connect(*a, **k)

    db = str(tmp_path / "burst.db")
    store = Store.open(db, vault_key=os.urandom(32), hmac_key=os.urandom(32))
    Demo(store, seed=3).seed()
    app = create_app(
        ApiDeps(
            store=store,
            auth=AdminAuth("x" * 16),
            demo=True,  # no login, so the burst exercises the DB, not auth
            dist_dir=None,
            slack_status=demo_status,
            telegram_status=lambda: {"connected": True, "demo": True},
            names=SlackNames(NameCache(db), None, None),
            allowed_hosts=["127.0.0.1"],
        )
    )
    port = _free_port()
    srv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    t = threading.Thread(target=srv.run, daemon=True)
    t.start()
    deadline = time.monotonic() + 10
    while not srv.started:
        assert time.monotonic() < deadline, "server did not start"
        time.sleep(0.05)
    monkeypatch.setattr(dbmod.sqlite3, "connect", counting_connect)
    yield f"http://127.0.0.1:{port}", store, opened
    srv.should_exit = True
    t.join(10)


def test_200_concurrent_requests_do_not_hang(server):
    base, _, opened = server
    vault_ids = [v["id"] for v in httpx.get(base + "/api/vault", params={"range": "[0,49]"}).json()]
    assert vault_ids

    def one(i: int) -> int:
        with httpx.Client(timeout=20) as c:
            if i % 7 == 0:
                vid = vault_ids[i % len(vault_ids)]
                return c.post(
                    f"{base}/api/vault/{vid}/unlock", json={"reason": "burst test of unlock"}
                ).status_code
            return c.get(base + PATHS[i % len(PATHS)]).status_code

    t0 = time.monotonic()
    with ThreadPoolExecutor(max_workers=100) as pool:
        futures = [pool.submit(one, i) for i in range(200)]
        done, not_done = wait(futures, timeout=60)
    assert not not_done, f"{len(not_done)} requests still hanging after 60 s"
    codes = [f.result() for f in done]
    assert codes.count(200) == 200, codes
    assert time.monotonic() - t0 < 60
    # Connections are reused per worker thread, not opened per DB call (the old code opened
    # one for every call: several per request, so well over 200 here).
    assert len(opened) <= 45, f"{len(opened)} connections opened for 200 requests"


def test_burst_keeps_both_chains_intact(server):
    base, store, _ = server
    vid = httpx.get(base + "/api/vault").json()[0]["id"]

    def unlock(_: int) -> int:
        return httpx.post(
            f"{base}/api/vault/{vid}/unlock", json={"reason": "chain check under burst"}, timeout=20
        ).status_code

    with ThreadPoolExecutor(max_workers=50) as pool:
        codes = list(pool.map(unlock, range(100)))
    assert codes.count(200) == 100
    assert store.access.verify_chain().ok
    assert store.audit.verify_chain().ok
    assert sum(r["action"] == "vault_unlock" for r in store.access.rows()) >= 100


def test_open_transaction_is_rolled_back_on_error(tmp_path):
    from ossdlp.store.db import connect, init_db

    db = str(tmp_path / "tx.db")
    init_db(db)
    with pytest.raises(RuntimeError), connect(db) as conn:
        conn.execute("BEGIN IMMEDIATE")
        raise RuntimeError("boom")
    with connect(db) as conn:
        assert not conn.in_transaction
    # another connection can take the write lock straight away
    other = sqlite3.connect(db, timeout=1, isolation_level=None)
    other.execute("BEGIN IMMEDIATE")
    other.execute("ROLLBACK")
    other.close()


def test_connection_reused_per_thread_and_separate_across_threads(tmp_path):
    from ossdlp.store.db import close_thread_connections, connect

    db = str(tmp_path / "reuse.db")
    with connect(db) as a, connect(db) as b:
        assert a is b
    with connect(db) as c:
        assert c is a
    seen = []
    t = threading.Thread(target=lambda: seen.append(connect(db).__enter__()))
    t.start()
    t.join()
    assert seen[0] is not a
    close_thread_connections()
