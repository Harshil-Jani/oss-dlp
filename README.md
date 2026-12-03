<p align="center"><img src="assets/brand/icon.svg" width="96" height="96" alt="OSS-DLP icon"></p>

# OSS-DLP

**Keep secrets out of Slack and Telegram.**

Your AI agent can read every secret your team ever pasted into Slack. OSS-DLP removes new ones
right after they are posted. Free, open source, and it runs on your own server.

> **Early release (v0).** Slack and Telegram are live and have been tested on a real free Slack workspace and a real Telegram group. Please [open an issue](https://github.com/Harshil-Jani/oss-dlp/issues) if something breaks.


![OSS-DLP end to end: a key and a PAN removed in Slack, the author told to rotate, the admin dashboard keeping the proof](assets/demo/end-to-end.gif)

Full video (40 s, 1080p): [assets/demo/end-to-end.mp4](assets/demo/end-to-end.mp4)

## Screenshots

| | |
|---|---|
| ![Overview: every catch, split by Slack and Telegram](assets/screenshots/overview.jpg) | ![Findings: filter by secret type](assets/screenshots/findings.jpg) |
| **Overview.** Every catch, split by connector, with the change since last period. | **Findings.** Type chips with counts: AWS keys, PANs, card numbers and more. |
| ![Connectors: one row per tool, expand for details](assets/screenshots/connectors-open.jpg) | ![Vault: encrypted originals, unlock needs a reason](assets/screenshots/vault.jpg) |
| **Connectors.** One row per tool. Expand to see what it can and cannot do. | **Vault.** Originals stay encrypted. Unlocking needs a written reason. |
| ![Audit log: hash-chained, masked values only](assets/screenshots/audit.jpg) | ![Access log: who touched the vault](assets/screenshots/access.jpg) |
| **Audit log.** Every removal and alert, hash-chained, masked values only. | **Access log.** Who unlocked what and why, kept apart from detections. |

Screenshots use `ossdlp demo` data. Every value is fake.

## Guides

The same guides as web pages: https://harshil-jani.github.io/oss-dlp/docs/start.html

| I want to | Read |
|---|---|
| Set it up for my company, step by step | [docs/START.md](docs/START.md) |
| Try it in one minute | [Try it in one command](#try-it-in-one-command), [docs/DEMO.md](docs/DEMO.md) |
| Run it for my team on a server | [docs/DEPLOY.md](docs/DEPLOY.md) |
| Connect Slack | [docs/connectors/slack.md](docs/connectors/slack.md) |
| Connect Telegram | [docs/connectors/telegram.md](docs/connectors/telegram.md) |
| Use the dashboard | [docs/ADMIN.md](docs/ADMIN.md) |
| Know exactly what it detects | [docs/DETECTION.md](docs/DETECTION.md) |
| Fix a problem | [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) |
| Write a new connector | [docs/connectors/TEMPLATE.md](docs/connectors/TEMPLATE.md) |

## What it does

1. Watches the Slack channels you invite it to, including edits and thread replies.
2. Finds API keys, private keys, database passwords and Indian ID numbers (Aadhaar, PAN, card numbers).
3. Deletes the message, posts a masked notice, tells the poster how to fix it, and logs it.

## Why now

AI assistants and agents now get read access to Slack, tickets and docs. Whatever they can read,
they can repeat.

- An API key pasted into a channel two years ago is still sitting there.
- A customer's Aadhaar number in a support thread is still sitting there.
- Anyone, or any agent, with read access is one question away from finding them.

OSS-DLP stops new ones from piling up. It does not clean out old messages (see [Limits](#limits)).

## How it works

```
Someone posts in a channel the bot is in
        |
        v
OSS-DLP scans the text on your server
        |
        +-- sure it is a secret or ID? (high confidence)
        |        1. Locks the original in an encrypted vault
        |        2. Deletes the message
        |        3. Posts a notice in its place, with the value masked
        |        4. Privately tells the poster what to rotate or revoke
        |        5. Writes an audit row you can verify later
        |
        +-- not sure? (low confidence)
                 Posts an alert to your admin channel. Nothing is deleted.
```

The notice in the channel looks like this:

```text
@asha's message was removed: it contained an AWS key `AKIA****WXYZ`.
```

The rest of the message is not reposted.

## Quickstart

### Try it in one command

```bash
docker run --rm -p 127.0.0.1:8788:8788 ghcr.io/harshil-jani/oss-dlp demo
```

Open http://127.0.0.1:8788. The dashboard is filled with fake findings, no tokens and no
password needed. Ctrl+C stops it and deletes the data. From a clone of this repo,
`docker compose --profile demo up` does the same. Without Docker: `uv run ossdlp demo --simulate` (a new fake finding every 10 seconds).

### Run it for your Slack workspace

About 15 minutes. You need Docker (Compose v2.24+) and a Slack workspace where you are an
owner or admin. If you create a free workspace for testing, you are its owner. Deploying on a
server for a company, with HTTPS, backups and upgrades: [docs/DEPLOY.md](docs/DEPLOY.md).

#### 1. Create the Slack app

1. Open https://api.slack.com/apps and choose **Create New App > From a manifest**.
2. Pick your workspace.
3. Paste [`ossdlp/connectors/slack/manifest.yaml`](ossdlp/connectors/slack/manifest.yaml) and create the app.

#### 2. Get the three tokens

1. **Basic Information > App-Level Tokens > Generate Token and Scopes.** Add `connections:write`. Copy the `xapp-...` token.
2. **OAuth & Permissions > Install to Workspace.** A workspace owner or admin must click Install.
3. On the same page, copy the **Bot User OAuth Token** (`xoxb-...`) and the **User OAuth Token** (`xoxp-...`).

Treat all three like passwords.

#### 3. Configure

```bash
git clone https://github.com/Harshil-Jani/oss-dlp.git
cd oss-dlp
./scripts/init.sh
```

`init.sh` writes `.env` with a fresh vault key, HMAC key and admin password (printed once), and
copies `ossdlp.example.yaml` to `ossdlp.yaml`. It never overwrites an existing file. Then:

1. In `.env`, paste the tokens: `xapp-...` into `SLACK_APP_TOKEN`, `xoxb-...` into `SLACK_BOT_TOKEN`, `xoxp-...` into `SLACK_ADMIN_USER_TOKEN`.
2. Back up `OSSDLP_VAULT_KEY` from `.env`. Without it, the vault cannot be read.
3. In `ossdlp.yaml`, set `admin_channel` to your admin channel's ID.

#### 4. Run

```bash
docker compose --profile slack up -d
docker compose logs -f slack
```

Add `--profile telegram` for the [Telegram connector](docs/connectors/telegram.md). The log
should show `starting Socket Mode`. Socket Mode means no public URL and no open ports. The
admin dashboard is on http://127.0.0.1:8787 (sign in with `OSSDLP_ADMIN_PASSWORD` from `.env`).

Without Docker: `uv sync`, `set -a; source .env; set +a`, `uv run ossdlp slack`
([docs/SETUP.md](docs/SETUP.md)).

#### 5. Invite and test

1. In each channel to guard, and in the admin channel, run `/invite @OSS-DLP`.
2. Make sure the admin who installed the app is also a member of those channels.
3. Post a test key: `AKIA` followed by 16 characters from `A-Z` and `2-7`.
4. The message disappears, a masked notice takes its place, and you get a private note.

Full setup, settings and troubleshooting: [docs/connectors/slack.md](docs/connectors/slack.md).

## What it catches

| Kind | Examples |
|---|---|
| Cloud and code keys | AWS access keys and secret keys, GitHub tokens, Stripe live keys, Slack tokens |
| Credentials | Private keys (PEM), database URLs with a password, JWTs |
| Indian IDs | Aadhaar (checked with Verhoeff), PAN, card numbers (checked with Luhn) |

A number that fails its checksum is ignored. A bare 12-digit or card-length number with no
grouping and no context word ("aadhaar", "card", ...) only alerts the admin. Full rules:
[docs/DETECTION.md](docs/DETECTION.md).

## Connectors

| Tool | Status | What it does on a match | Action type |
|---|---|---|---|
| Slack | Live | Deletes the message, posts a masked notice | `delete_repost` |
| Telegram | Live (early) | In groups where the bot is admin: deletes the message, posts a masked notice | `delete_notice` |
| Chrome extension | Planned | Stops the send in the browser before it happens | `block_pre_send` |
| Zendesk | Planned | Masks the text inside the ticket comment | `redact_in_place` |
| Jira | Planned | Edits the comment to mask the value | `redact_in_place` |
| Gmail | Planned | Labels or quarantines the email (Gmail cannot edit a delivered email) | `quarantine` |

Every connector doc follows [docs/connectors/TEMPLATE.md](docs/connectors/TEMPLATE.md).

## Limits

1. **It acts after posting.** People in the channel can see the message for a moment before it goes. It cannot block a message before it is sent in Slack.
2. **It needs an owner or admin token.** Only owners and admins can delete other people's messages in Slack, so the app must be installed by one.
3. **New messages only.** It does not scan or clean messages posted before it was running.
4. **Channels and the installing admin's DMs, text only.** Other people's DMs to the admin only alert, never delete. No files, attachments or canvases.
5. **Tested on a free Slack workspace only.** Paid plans and Enterprise Grid are untested.
6. **Telegram private notes need `/start`.** The bot can only message people who have sent it `/start` once. The group notice works for everyone.

## Day to day

**Admin dashboard:** http://127.0.0.1:8787 (the `admin` service, or `ossdlp serve`). Overview, findings, audit
log, vault (unlock and restore with a reason), connectors and settings. See
[docs/ADMIN.md](docs/ADMIN.md).

| Task | Command |
|---|---|
| Admin dashboard | `ossdlp serve` (needs `OSSDLP_ADMIN_PASSWORD`, build the UI once: `cd admin && npm ci && npm run build`) |
| Scan some text | `ossdlp scan "text"` |
| Export the audit log | `ossdlp audit export --out audit.csv` |
| Check the audit log was not changed | `ossdlp audit verify` |
| Read one removed message (logged) | `ossdlp vault unlock <vault id> --actor you@example.com --reason "ticket 123"` |
| Send a removed message back to its author by DM | `ossdlp slack-restore <vault id> --actor you@example.com --reason "false alarm"` |

With Docker, put `docker compose exec admin` in front of each one (`exec slack` for
`slack-restore`), and drop `--out audit.csv` (the container is read-only, so write it with
`> audit.csv` on the host). Backups: `docker compose exec -T admin ossdlp backup - > backup.db`.

## Get it deployed for your team

Don't want to run it yourself? The maintainer can set it up on your server, connect your tools
and keep it running, as paid work.

1. Open an issue titled **Deploy for my team**: [new issue](https://github.com/Harshil-Jani/oss-dlp/issues/new?title=Deploy%20for%20my%20team).
2. Or reach out through the [GitHub Sponsors page](https://github.com/sponsors/Harshil-Jani).

The code stays the same free code. You pay for the setup and upkeep.

## Sponsors

OSS-DLP is free. If it saves you a leaked key, help keep it going:

- [GitHub Sponsors](https://github.com/sponsors/Harshil-Jani)
- [Buy Me a Coffee](https://buymeacoffee.com/harshiljani)

## Licence

[AGPL-3.0](LICENSE). Use it, change it and self-host it for free. If you change it and offer it
to others over a network, share your changes under the same licence.

Third-party notices: [NOTICE](NOTICE).
