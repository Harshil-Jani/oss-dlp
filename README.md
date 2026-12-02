# Taala

Taala finds secrets and Indian ID numbers that people paste into work tools, removes them,
and keeps proof that it did. It runs on your own server. Your data never leaves it.

Status: private, pre-v0. Slack is the first tool.

## How it works

```
message posted in Slack
   -> Khoj finds an AWS key / Aadhaar / PAN / card number
   -> Chowki (Slack) deletes the message and reposts a masked copy
   -> Tijori locks the original in an encrypted vault and writes the audit log
   -> the poster gets a private note: rotate this key now
```

## The three layers

| Layer | Name | What it does |
|---|---|---|
| Discovery | **Khoj** (`khoj/`) | The scanner. Finds secrets and IDs in text, checks the math behind each number, scores confidence. Plain library, no network. |
| App | **Chowki** (`chowki/<tool>/`) | One guard post per tool. Listens for messages, asks Khoj, takes the action the tool allows (Slack: delete + masked repost). |
| Store | **Tijori** (`tijori/`) | The safe. Holds removed originals encrypted, auto-expires them, unlocks only with a logged reason. Also keeps the audit log (never the raw value). |

Later: **Bazaar**, a catalogue of Chowkis that anyone can write against the connector kit.

## Defaults

- Auto-delete is on for high-confidence finds (known key formats, checksum-valid IDs).
- Low-confidence finds (a bare 12-digit number with no context) only alert the admin.
- Originals in Tijori expire after 7 days. Every unlock is logged.

## Layout

```
khoj/            discovery engine (Python package)
chowki/slack/    Slack guard (Socket Mode, no public URL needed)
tijori/          vault + audit log
deploy/          docker compose
docs/            architecture and decisions
```
