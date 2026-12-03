"""ossdlp command line.

ossdlp scan "<text>"            print findings (masked) for a piece of text; "-" reads stdin
ossdlp audit export [--out F]   write the audit log as CSV (stdout by default)
ossdlp audit verify             check the audit hash chain
ossdlp access export [--out F]  write the access log (unlocks, restores, failed logins) as CSV
ossdlp access verify            check the access log hash chain
ossdlp vault purge              delete expired vault entries
ossdlp vault unlock ID --actor A --reason R   decrypt one entry (logged)
ossdlp keygen                   print fresh OSSDLP_VAULT_KEY, OSSDLP_HMAC_KEY and
                                OSSDLP_ADMIN_PASSWORD values
ossdlp serve [--host H] [--port P]   admin dashboard + API (default 127.0.0.1:8787)
ossdlp slack [--config F]       run the Slack connector (Socket Mode)
ossdlp telegram [--config F]    run the Telegram connector (long polling)
ossdlp healthcheck [--heartbeat] container health check (admin HTTP, or connector heartbeat)
ossdlp backup OUT               consistent copy of the database while it runs ("-" = stdout)
ossdlp demo [--simulate]        dashboard with fake data on 127.0.0.1:8788, no tokens needed
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence

from ossdlp.connectors.slack.config import ConfigError
from ossdlp.scanner import scan
from ossdlp.store import AuditLog, Store, VaultError
from ossdlp.store.db import default_db_path
from ossdlp.store.keys import KeyConfigError, generate_key, load_hmac_key


def _cmd_scan(args: argparse.Namespace) -> int:
    text = sys.stdin.read() if args.text == "-" else args.text
    findings = scan(text)
    if args.json:
        print(
            json.dumps(
                [
                    {
                        "entity_type": f.entity_type,
                        "start": f.start,
                        "end": f.end,
                        "confidence": f.confidence.value,
                        "masked": f.masked,
                    }
                    for f in findings
                ],
                indent=2,
            )
        )
        return 0
    if not findings:
        print("no findings")
        return 0
    for f in findings:
        print(f"{f.entity_type:22} {f.confidence.value:4}  {f.start}-{f.end}  {f.masked}")
    return 0


def _audit(args: argparse.Namespace) -> AuditLog:
    return AuditLog(args.db or default_db_path(), load_hmac_key())


def _cmd_audit_export(args: argparse.Namespace) -> int:
    log = _audit(args)
    if args.out:
        with open(args.out, "w", newline="") as fh:
            n = log.export_csv(fh)
        print(f"wrote {n} rows to {args.out}", file=sys.stderr)
    else:
        log.export_csv(sys.stdout)
    return 0


def _cmd_audit_verify(args: argparse.Namespace) -> int:
    status = _audit(args).verify_chain()
    if status.ok:
        print(f"audit chain ok ({status.rows} rows)")
        return 0
    print(f"audit chain BROKEN at row {status.first_bad_id} ({status.rows} rows)")
    return 1


def _access(args: argparse.Namespace):
    from ossdlp.store import AccessLog

    return AccessLog(args.db or default_db_path())


def _cmd_access_export(args: argparse.Namespace) -> int:
    log = _access(args)
    if args.out:
        with open(args.out, "w", newline="") as fh:
            n = log.export_csv(fh)
        print(f"wrote {n} rows to {args.out}", file=sys.stderr)
    else:
        log.export_csv(sys.stdout)
    return 0


def _cmd_access_verify(args: argparse.Namespace) -> int:
    status = _access(args).verify_chain()
    if status.ok:
        print(f"access log chain ok ({status.rows} rows)")
        return 0
    print(f"access log chain BROKEN at row {status.first_bad_id} ({status.rows} rows)")
    return 1


def _cmd_vault_purge(args: argparse.Namespace) -> int:
    n = Store.open(args.db).vault.purge_expired()
    print(f"purged {n} expired entries")
    return 0


def _cmd_vault_unlock(args: argparse.Namespace) -> int:
    try:
        entry = Store.open(args.db).vault.unlock(args.id, args.actor, args.reason)
    except VaultError as e:
        print(str(e), file=sys.stderr)
        return 1
    print(f"# vault {entry.id} channel={entry.channel} user={entry.user} ts={entry.message_ts}")
    print(entry.text)
    return 0


def _cmd_keygen(_: argparse.Namespace) -> int:
    from ossdlp.api.auth import generate_password

    print(f"OSSDLP_VAULT_KEY={generate_key()}")
    print(f"OSSDLP_HMAC_KEY={generate_key()}")
    print(f"OSSDLP_ADMIN_PASSWORD={generate_password()}")
    return 0


LOOPBACK = {"127.0.0.1", "localhost", "::1"}


def _cmd_serve(args: argparse.Namespace) -> int:
    import os

    import uvicorn

    from ossdlp.api import ApiDeps, create_app
    from ossdlp.api.auth import ADMIN_PASSWORD_ENV, AdminAuth, generate_password
    from ossdlp.connectors.slack.config import SlackConfig

    password = os.environ.get(ADMIN_PASSWORD_ENV)
    if not password:
        password = generate_password()
        print(
            f"{ADMIN_PASSWORD_ENV} is not set. Password for this run only (shown once):\n"
            f"  {password}\n"
            f"Set {ADMIN_PASSWORD_ENV} in your environment to keep it across restarts.",
            file=sys.stderr,
        )
    if args.host not in LOOPBACK and os.environ.get("OSSDLP_IN_CONTAINER") == "1":
        print(
            f"listening on {args.host} inside the container; the host decides who can "
            "reach it (compose publishes it on 127.0.0.1 by default).",
            file=sys.stderr,
        )
    elif args.host not in LOOPBACK:
        print(
            f"warning: listening on {args.host}, not localhost. Put it behind HTTPS and "
            "restrict who can reach it.",
            file=sys.stderr,
        )
    config = SlackConfig.load(args.config)
    store = Store.open(args.db, expiry_days=config.vault_expiry_days)
    hosts = ["127.0.0.1", "localhost", "[::1]"]
    if args.host not in LOOPBACK:
        hosts.append(args.host)
    extra = os.environ.get("OSSDLP_ALLOWED_HOSTS", "")
    hosts += [h.strip() for h in extra.split(",") if h.strip()]
    app = create_app(
        ApiDeps(store=store, auth=AdminAuth(password), config_path=args.config, allowed_hosts=hosts)
    )
    print(f"OSS-DLP admin on http://{args.host}:{args.port}", file=sys.stderr)
    uvicorn.run(app, host=args.host, port=args.port, log_level="info", access_log=False)
    return 0


def _cmd_slack(args: argparse.Namespace) -> int:
    from ossdlp.connectors.slack.app import main as slack_main

    slack_main(args.config)
    return 0


def _cmd_slack_restore(args: argparse.Namespace) -> int:
    from ossdlp.connectors.slack.app import restore

    try:
        return restore(args.id, args.actor, args.reason, args.config)
    except VaultError as e:
        print(str(e), file=sys.stderr)
        return 1


def _cmd_telegram(args: argparse.Namespace) -> int:
    from ossdlp.connectors.telegram.app import main as telegram_main

    telegram_main(args.config)
    return 0


def _cmd_demo(args: argparse.Namespace) -> int:
    from ossdlp.demo import run

    return run(
        host=args.host,
        port=args.port,
        data=args.data,
        open_browser=not args.no_open,
        simulate=args.simulate,
    )


def _cmd_backup(args: argparse.Namespace) -> int:
    """Online backup with SQLite's backup API: consistent even while connectors write
    (copying the .db file alone can miss pages still in the -wal file)."""
    import os
    import shutil
    import sqlite3
    import tempfile

    src_path = args.db or default_db_path()
    if not os.path.exists(src_path):
        print(f"error: no database at {src_path}", file=sys.stderr)
        return 1
    fd, tmp = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    try:
        src = sqlite3.connect(f"file:{src_path}?mode=ro", uri=True, timeout=30)
        dst = sqlite3.connect(tmp)
        try:
            src.backup(dst)
            ok = dst.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        finally:
            dst.close()
            src.close()
        if not ok:
            print("error: integrity check of the copy failed", file=sys.stderr)
            return 1
        if args.out == "-":
            with open(tmp, "rb") as fh:
                shutil.copyfileobj(fh, sys.stdout.buffer)
            sys.stdout.buffer.flush()
        else:
            shutil.move(tmp, args.out)
        print(
            f"backup ok ({os.path.getsize(args.out) if args.out != '-' else 'stdout'})",
            file=sys.stderr,
        )
        return 0
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def _cmd_healthcheck(args: argparse.Namespace) -> int:
    from pathlib import Path

    from ossdlp.health import (
        check_heartbeat,
        check_http,
        heartbeat_path,
        pid1_argv,
        role_from_cmdline,
    )

    if args.auto:  # the image's HEALTHCHECK: decide from what PID 1 is running
        argv = pid1_argv()
        if argv is None:
            print("unhealthy: cannot read /proc/1/cmdline", file=sys.stderr)
            return 1
        role, port = role_from_cmdline(argv)
        if role == "none":
            print("healthy: one-off command")
            return 0
        args.heartbeat = role == "heartbeat"
        if port:
            args.port = port
    if args.heartbeat:
        path = Path(args.file) if args.file else heartbeat_path()
        if path is None:
            print("unhealthy: OSSDLP_HEARTBEAT_FILE is not set", file=sys.stderr)
            return 1
        ok, msg = check_heartbeat(path, args.max_age)
    else:
        ok, msg = check_http(f"http://127.0.0.1:{args.port}/api/health")
    print(("healthy: " if ok else "unhealthy: ") + msg, file=sys.stdout if ok else sys.stderr)
    return 0 if ok else 1


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="ossdlp", description="OSS-DLP data-leak guard")
    p.add_argument("--db", help="SQLite path (default: $OSSDLP_DB_PATH or data/ossdlp.db)")
    sub = p.add_subparsers(dest="command", required=True)

    s = sub.add_parser("scan", help="scan text and print masked findings")
    s.add_argument("text", help='text to scan, or "-" to read stdin')
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=_cmd_scan)

    a = sub.add_parser("audit", help="audit log").add_subparsers(dest="audit_cmd", required=True)
    e = a.add_parser("export", help="write the audit log as CSV")
    e.add_argument("--out", help="file to write (default stdout)")
    e.set_defaults(func=_cmd_audit_export)
    a.add_parser("verify", help="check the hash chain").set_defaults(func=_cmd_audit_verify)

    ac = sub.add_parser("access", help="access log").add_subparsers(
        dest="access_cmd", required=True
    )
    ae = ac.add_parser("export", help="write the access log as CSV")
    ae.add_argument("--out", help="file to write (default stdout)")
    ae.set_defaults(func=_cmd_access_export)
    ac.add_parser("verify", help="check the hash chain").set_defaults(func=_cmd_access_verify)

    v = sub.add_parser("vault", help="vault").add_subparsers(dest="vault_cmd", required=True)
    v.add_parser("purge", help="delete expired entries").set_defaults(func=_cmd_vault_purge)
    u = v.add_parser("unlock", help="decrypt one entry (writes an audit row)")
    u.add_argument("id")
    u.add_argument("--actor", required=True, help="who is unlocking")
    u.add_argument("--reason", required=True, help="why (stored in the audit log)")
    u.set_defaults(func=_cmd_vault_unlock)

    sub.add_parser("keygen", help="print fresh keys").set_defaults(func=_cmd_keygen)

    sv = sub.add_parser("serve", help="run the admin dashboard and API")
    sv.add_argument("--host", default="127.0.0.1", help="bind address (default 127.0.0.1)")
    sv.add_argument("--port", type=int, default=8787)
    sv.add_argument("--config", help="path to ossdlp.yaml (default: $OSSDLP_CONFIG)")
    sv.set_defaults(func=_cmd_serve)

    dm = sub.add_parser("demo", help="dashboard with fake data, no tokens needed")
    dm.add_argument(
        "--host",
        default=None,
        help="localhost only, no password (default 127.0.0.1; 0.0.0.0 inside the image)",
    )
    dm.add_argument("--port", type=int, default=8788)
    dm.add_argument("--data", help="keep the demo store in this folder (default: temp, removed)")
    dm.add_argument("--no-open", action="store_true", help="do not open the browser")
    dm.add_argument("--simulate", action="store_true", help="add a new fake finding every ~10 s")
    dm.set_defaults(func=_cmd_demo)

    tg = sub.add_parser("telegram", help="run the Telegram connector")
    tg.add_argument("--config", help="path to ossdlp.yaml (default: $OSSDLP_CONFIG)")
    tg.set_defaults(func=_cmd_telegram)

    bk = sub.add_parser("backup", help="consistent copy of the database while it runs")
    bk.add_argument("out", help='file to write, or "-" for stdout')
    bk.set_defaults(func=_cmd_backup)

    hc = sub.add_parser("healthcheck", help="container health check")
    hc.add_argument("--auto", action="store_true", help="pick the check from PID 1 (image)")
    hc.add_argument("--heartbeat", action="store_true", help="check a connector heartbeat file")
    hc.add_argument("--file", help="heartbeat file (default: $OSSDLP_HEARTBEAT_FILE)")
    hc.add_argument("--max-age", type=float, default=120, help="seconds (default 120)")
    hc.add_argument("--port", type=int, default=8787, help="admin port to probe (default 8787)")
    hc.set_defaults(func=_cmd_healthcheck)

    sl = sub.add_parser("slack", help="run the Slack connector")
    sl.add_argument("--config", help="path to ossdlp.yaml (default: $OSSDLP_CONFIG)")
    sl.set_defaults(func=_cmd_slack)

    r = sub.add_parser("slack-restore", help="send a removed original privately (DM) to its author")
    r.add_argument("id", help="vault id")
    r.add_argument("--actor", required=True)
    r.add_argument("--reason", required=True)
    r.add_argument("--config", help="path to ossdlp.yaml")
    r.set_defaults(func=_cmd_slack_restore)
    return p


def _exit_on_sigterm(signum: int, frame: object) -> None:
    raise SystemExit(0)


def main(argv: Sequence[str] | None = None) -> int:
    import signal

    # In a container ossdlp is PID 1, and PID 1 ignores SIGTERM unless it sets a handler,
    # so `docker stop` would wait 10 s and kill it. Exit cleanly instead. (uvicorn, used
    # by serve and demo, installs its own handlers on top of this.)
    if signal.getsignal(signal.SIGTERM) is signal.SIG_DFL:
        signal.signal(signal.SIGTERM, _exit_on_sigterm)
    args = build_parser().parse_args(argv)
    try:
        return int(args.func(args))
    except (KeyConfigError, ConfigError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    except PermissionError as e:  # e.g. ossdlp.yaml mounted but not readable by uid 10001
        print(
            f"error: cannot read {e.filename}: permission denied. In Docker the container "
            "runs as uid 10001; make the file readable (chmod 644).",
            file=sys.stderr,
        )
        return 2
    except ValueError as e:  # e.g. OSSDLP_ADMIN_PASSWORD shorter than 12 characters
        if "OSSDLP_" not in str(e):
            raise
        print(f"error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
