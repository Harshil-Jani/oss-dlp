"""ossdlp command line.

ossdlp scan "<text>"            print findings (masked) for a piece of text; "-" reads stdin
ossdlp audit export [--out F]   write the audit log as CSV (stdout by default)
ossdlp audit verify             check the audit hash chain
ossdlp vault purge              delete expired vault entries
ossdlp vault unlock ID --actor A --reason R   decrypt one entry (logged)
ossdlp keygen                   print fresh OSSDLP_VAULT_KEY and OSSDLP_HMAC_KEY values
ossdlp slack [--config F]       run the Slack connector (Socket Mode)
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence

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
    print(f"OSSDLP_VAULT_KEY={generate_key()}")
    print(f"OSSDLP_HMAC_KEY={generate_key()}")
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

    v = sub.add_parser("vault", help="vault").add_subparsers(dest="vault_cmd", required=True)
    v.add_parser("purge", help="delete expired entries").set_defaults(func=_cmd_vault_purge)
    u = v.add_parser("unlock", help="decrypt one entry (writes an audit row)")
    u.add_argument("id")
    u.add_argument("--actor", required=True, help="who is unlocking")
    u.add_argument("--reason", required=True, help="why (stored in the audit log)")
    u.set_defaults(func=_cmd_vault_unlock)

    sub.add_parser("keygen", help="print fresh keys").set_defaults(func=_cmd_keygen)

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


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return int(args.func(args))
    except KeyConfigError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
