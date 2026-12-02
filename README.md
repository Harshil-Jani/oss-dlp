# OSS-DLP

OSS-DLP finds secrets and Indian ID numbers that people paste into work tools, removes them,
and keeps proof that it did. It runs on your own server. Your data never leaves it.

Status: private, pre-v0. Slack is the first tool.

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

## Layout

```
ossdlp/scanner/            discovery layer (Python package, no network)
ossdlp/connectors/slack/   Slack guard (Socket Mode, no public URL needed)
ossdlp/store/              vault + audit log (SQLite)
ossdlp/cli.py              ossdlp command
deploy/                      Dockerfile + docker compose
docs/                        setup, detection rules, Slack notes
tests/
```
