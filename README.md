# Maskline

Maskline finds secrets and Indian ID numbers that people paste into work tools, removes them,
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
| Scanner | `maskline/scanner/` | Finds secrets and IDs in text, checks the math behind each number, scores confidence. Plain library, no network. |
| Connectors | `maskline/connectors/<tool>/` | One guard per tool. Listens for messages, asks the scanner, takes the action the tool allows (Slack: delete + masked repost). |
| Store | `maskline/store/` | `vault.py` holds removed originals encrypted, auto-expires them, unlocks only with a logged reason. `audit.py` keeps the hash-chained audit log (never the raw value). |

Later: a **registry** of connectors that anyone can write against the connector interface.

## Defaults

- Auto-delete is on for high-confidence finds (known key formats, checksum-valid IDs).
- Low-confidence finds (a bare 12-digit number with no context) only alert the admin.
- Originals in the vault expire after 7 days. Every unlock is logged.

## Layout

```
maskline/scanner/            discovery layer (Python package, no network)
maskline/connectors/slack/   Slack guard (Socket Mode, no public URL needed)
maskline/store/              vault + audit log (SQLite)
maskline/cli.py              maskline command
deploy/                      Dockerfile + docker compose
docs/                        setup, detection rules, Slack notes
tests/
```
