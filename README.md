# OSS-DLP

OSS-DLP finds secrets and Indian ID numbers that people paste into work tools, removes them,
and keeps proof that it did. It runs on your own server. Your data never leaves it.

Status: private, v0 in progress. Slack is the first tool. See [Status](#status).

## How it works

```
message posted in Slack
   -> the scanner finds an AWS key / Aadhaar / PAN / card number
   -> the Slack connector deletes the message and reposts a masked copy
   -> the store locks the original in an encrypted vault and writes the audit log
   -> the poster gets a private note: rotate this key now
```

## The three layers

| Layer | Where | What it does |
|---|---|---|
| Scanner | `ossdlp/scanner/` | Finds secrets and IDs in text, checks the math behind each number, scores confidence. Plain library, no network. |
| Connectors | `ossdlp/connectors/<tool>/` | One guard per tool. Listens for messages, asks the scanner, takes the action the tool allows (Slack: delete + masked repost). |
| Store | `ossdlp/store/` | `vault.py` holds removed originals encrypted, auto-expires them, unlocks only with a logged reason. `audit.py` keeps the hash-chained audit log (never the raw value). |

Later: a **registry** of connectors that anyone can write against the connector interface.

## Defaults

- Auto-delete is on for high-confidence finds (known key formats, checksum-valid IDs).
- Low-confidence finds (a bare 12-digit number with no context) only alert the admin.
- Originals in the vault expire after 7 days. Every unlock is logged.
- Restoring a removed message sends the original privately (DM) to its author, never a
  public repost.

## Quick start

```bash
uv sync
uv run ossdlp scan "my key is AKIA... and aadhaar 2345 6789 0124"
uv run pytest
```

Run the Slack connector: see [docs/SETUP.md](docs/SETUP.md). Detection rules:
[docs/DETECTION.md](docs/DETECTION.md). What Slack's API allows: [docs/SLACK.md](docs/SLACK.md).

| Command | What it does |
|---|---|
| `ossdlp scan "<text>"` | print findings, masked (`-` reads stdin, `--json` for JSON) |
| `ossdlp audit export [--out F]` | audit log as CSV |
| `ossdlp audit verify` | check the audit hash chain |
| `ossdlp vault purge` | delete expired originals (also runs hourly inside the connector) |
| `ossdlp vault unlock ID --actor A --reason R` | read one original (audited) |
| `ossdlp slack-restore ID --actor A --reason R` | DM a removed original to its author (audited) |
| `ossdlp keygen` | print fresh `OSSDLP_VAULT_KEY` and `OSSDLP_HMAC_KEY` |
| `ossdlp slack` | run the Slack connector (Socket Mode) |

## Layout

```
ossdlp/scanner/            discovery layer (Python package, no network)
ossdlp/connectors/slack/   Slack guard (Socket Mode, no public URL needed)
ossdlp/store/              vault + audit log (SQLite)
ossdlp/cli.py              ossdlp command
deploy/                    Dockerfile + docker compose
docs/                      setup, detection rules, Slack notes
tests/
```

## Status

**Works and is tested (pytest, against a fake Slack client):**

- Scanner: AWS access key id and secret key (with context), GitHub, Stripe live, Slack
  tokens, PEM private keys, DB URLs with an inline password, JWT; Aadhaar (Verhoeff), PAN
  (holder-type letter), card numbers (Luhn) with high/low confidence and masking. False
  positive tests cover order ids, phone numbers, timestamps and checksum-failing numbers.
- Store: AES-256-GCM vault with 7-day expiry, purge, unlock with actor + reason (audited);
  append-only hash-chained audit log with a per-row `schema_version`, HMAC fingerprints,
  `verify`, CSV export. Raw values never reach the audit table (tested against the DB file
  bytes).
- Slack guard: delete with the admin user token + masked repost (same thread for replies)
  + private note + admin notice; edits; low confidence and `alert` channels alert only;
  `off` channels ignored; bot and own messages ignored; a failed delete is never announced
  as a removal. Event dedupe is stored in the database, so a restart or a Slack retry does
  not act twice.
- Restore by DM to the author, CLI, Dockerfile and compose file.

**Not verified yet:**

- Nothing has run against a real Slack workspace. The Bolt wiring (`connectors/slack/app.py`)
  is untested; the event shapes in the tests are written from Slack's docs.
- Admin delete across plans and settings: Slack's help says owners/admins can delete
  members' messages on all subscriptions, in conversations "that they're part of".
  Behaviour per plan, the owner deletion-restriction setting and Enterprise Grid are
  untested. See [docs/SLACK.md](docs/SLACK.md).
- The Docker image has not been built yet (the compose file validates with
  `docker compose config`).
- Detection accuracy has not been benchmarked; there are no precision or recall numbers.

**Not in v0:** DMs and group DMs, files and attachments, other tools, admin UI, GSTIN /
UPI / IFSC / bank accounts.
