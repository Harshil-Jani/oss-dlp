# Slack connector

**Status: live, early release (v0). Tested against a simulated Slack, not yet on a real workspace.** Removes secrets and Indian ID numbers from Slack channels right after they
are posted, and keeps an audit trail.

## Capabilities

| | |
|---|---|
| Detect | Socket Mode events: new messages, edited messages and thread replies |
| Where | Public and private channels the bot is invited to |
| Action on a match | `delete_repost`: delete the message, post a masked notice in its place |
| Also | Private note to the poster, notice to the admin channel, encrypted vault copy, audit row |
| Restore | `notify_author`: the original goes back to its author only, by DM from the bot |
| Not covered | DMs, group DMs, files, attachments, canvases, messages from before it started |

## Scopes and why each is needed

| Token | Scope | Why |
|---|---|---|
| Bot | `channels:history` | Receive messages in public channels the bot is in |
| Bot | `groups:history` | Receive messages in private channels the bot is in |
| Bot | `chat:write` | Post the masked notice, the private note to the poster, admin alerts and restore DMs |
| User (owner or admin) | `chat:write` | Delete other people's messages |
| App-level | `connections:write` | Open the Socket Mode connection (made in app settings, not the manifest) |

Why a user token? Slack lets a bot token delete only the bot's own messages. A user token can
delete what that person could delete in Slack, and only owners and admins can delete other
people's messages. So the app must be installed by an owner or admin, and that person's token
does the deleting.

Not requested on purpose: `chat:write.public` (the bot must be invited to each channel),
`users:read`, `channels:read`, and DM scopes.

## Setup

About 15 minutes. You need to be a workspace owner or admin.

### 1. Create the app

1. Open https://api.slack.com/apps and choose **Create New App > From a manifest**.
2. Pick your workspace.
3. Paste `ossdlp/connectors/slack/manifest.yaml` (YAML tab) and create.

Socket Mode is already on in the manifest.

### 2. Get the tokens

1. **Basic Information > App-Level Tokens > Generate Token and Scopes.** Add `connections:write`. Copy the `xapp-...` value into `SLACK_APP_TOKEN`.
2. **OAuth & Permissions > Install to Workspace.** The person who clicks Install must be an owner or admin.
3. On **OAuth & Permissions**, copy the **Bot User OAuth Token** (`xoxb-...`) into `SLACK_BOT_TOKEN` and the **User OAuth Token** (`xoxp-...`) into `SLACK_ADMIN_USER_TOKEN`.

The admin user token can delete messages anywhere that admin can. Keep it secret.

### 3. Configure

```bash
cp .env.example .env
uv run ossdlp keygen >> .env       # needs uv
cp ossdlp.example.yaml ossdlp.yaml
```

1. Paste the three tokens into `.env`.
2. Delete the empty `OSSDLP_VAULT_KEY=` and `OSSDLP_HMAC_KEY=` lines from `.env`.
3. Back up `OSSDLP_VAULT_KEY` somewhere safe.
4. Edit `ossdlp.yaml` (see [Config](#config)).

### 4. Invite the bot and the admin

1. In each channel to guard, and in the admin channel, run `/invite @OSS-DLP`.
2. Add the admin who installed the app to each guarded channel too.

Slack's help says owners and admins can delete messages in channels "that they're part of".
Being a member is the safe choice.

### 5. Run

With Docker, from the repo root:

```bash
docker compose -f deploy/docker-compose.yml up -d --build
docker compose -f deploy/docker-compose.yml logs -f
```

Without Docker:

```bash
uv sync
set -a; source .env; set +a
uv run ossdlp slack --config ossdlp.yaml
```

The log should show `bot user U..., admin user U..., workspace T...` and `starting Socket Mode`.

### 6. Test

Post `AKIA` followed by 16 characters from `A-Z` and `2-7` in a guarded channel. The message
should disappear, a masked notice should appear, you should get a private note, and the admin
channel should get a removal notice.

## Config

### Environment (`.env`)

| Key | Required | What it is |
|---|---|---|
| `SLACK_BOT_TOKEN` | Yes | Bot token, `xoxb-...` |
| `SLACK_APP_TOKEN` | Yes | App-level token, `xapp-...`, with `connections:write` |
| `SLACK_ADMIN_USER_TOKEN` | Yes | User token of the owner or admin who installed the app, `xoxp-...` |
| `OSSDLP_VAULT_KEY` | Yes | Vault encryption key. Make it with `ossdlp keygen`. Lose it and the vault cannot be read |
| `OSSDLP_HMAC_KEY` | Yes | Secret used to fingerprint values in the audit log. Make it with `ossdlp keygen` |
| `OSSDLP_LOG_LEVEL` | No | Log level, default `INFO` |
| `OSSDLP_DB_PATH` | No | SQLite file, default `data/ossdlp.db` (`/data/ossdlp.db` in Docker) |
| `OSSDLP_CONFIG` | No | Path to `ossdlp.yaml`, default `ossdlp.yaml` (`/config/ossdlp.yaml` in Docker) |

OSS-DLP will not start without its keys. It never makes one up.

### `ossdlp.yaml`

```yaml
mode: auto
admin_channel: C0123ADMIN
vault_expiry_days: 7
restore: notify_author
channels:
  C0123SUPPORT: alert
  C0123RANDOM: "off"
```

| Key | Default | What it does |
|---|---|---|
| `mode` | `auto` | Default for every channel the bot is in. See modes below |
| `admin_channel` | none | Channel ID for alerts and removal notices. Invite the bot to it. If empty, alerts are only logged |
| `vault_expiry_days` | `7` | Days a removed original is kept before it is purged. Whole number, at least 1 |
| `restore` | `notify_author` | The only restore mode in this version |
| `channels` | empty | Per-channel mode, keyed by channel ID. Write `"off"` in quotes |

Modes:

1. `auto`: high-confidence matches are removed. Low-confidence matches alert the admin channel.
2. `alert`: every match only alerts the admin channel. Nothing is deleted.
3. `off`: the channel is ignored.

Find a channel ID: right-click the channel, **View channel details**, the ID is at the bottom.
Unknown keys stop the app with `unknown config keys: ...`, so typos show up at start.

## What happens on a match

In an `auto` channel, for a high-confidence match, in this order:

1. **Vault.** The full original message is encrypted (AES-256-GCM) and stored.
2. **Delete.** The message is deleted with the admin user token.
3. **Notice.** The bot posts in the same place (same thread for replies):
   ```text
   @asha's message was removed: it contained an AWS key `AKIA****WXYZ`.
   ```
   Only the masked value is shown. The rest of the message is not reposted.
4. **Private note.** Only the poster sees it. It names what was found, says what to do (for
   example, deactivate the AWS key in IAM and create a new one), and says the original is kept
   encrypted for the set number of days.
5. **Admin notice.** The admin channel gets who, where, what, and the vault ID.
6. **Audit.** One row per finding: masked value plus a keyed fingerprint, never the raw value.

If the delete fails, nothing is announced as removed. The vault copy is dropped, the admin channel
gets the Slack error, and the audit row says `delete_failed`.

Edits count. If someone edits a clean message to add a key, it is removed and the notice says
"edited message".

Low-confidence matches, and every match in an `alert` channel, only post an admin alert with the
message timestamp. Nothing is deleted.

## Restore

Restore sends a removed message back to its author, privately, by DM from the bot. It is never
reposted in the channel, because a bot cannot post as the author and a public repost would show
the value to everyone again.

```bash
ossdlp slack-restore <vault id> --actor you@example.com --reason "false alarm"
```

To only read a removed message yourself:

```bash
ossdlp vault unlock <vault id> --actor you@example.com --reason "ticket 123"
```

1. Both need `--actor` and `--reason`. Both are written to the audit log, allowed or refused.
2. After `vault_expiry_days` the original is gone and unlock is refused as `expired`.
3. Expired entries are purged every hour while the app runs. To purge now: `ossdlp vault purge`.

With Docker, put `docker compose -f deploy/docker-compose.yml exec slack` in front of any
`ossdlp` command. The container is read-only, so run `audit export` without `--out` and it
prints to the screen.

## Audit log

```bash
ossdlp audit export --out audit.csv
ossdlp audit verify
```

Each row stores the hash of the row before it. `audit verify` recomputes the chain and prints the
first row that does not match. The table refuses updates and deletes.

## Limits

1. **Acts after posting.** People in the channel can see the message for a moment. It cannot block a message before it is sent in Slack.
2. **Needs an owner or admin token** to delete other people's messages.
3. **New messages only.** Messages from before it started are not scanned.
4. **Channels and text only.** No DMs, group DMs, files, attachments or canvases.
5. **Not yet run on a real Slack workspace,** on any plan. Slack's help says admin delete is available on all plans. On Enterprise Grid, Slack can refuse deletes with `enterprise_is_restricted`.

Also by design:

- A bare 12-digit number or an ungrouped card number with no context word only alerts the admin.
- Stripe test keys are ignored. AWS secret keys are only caught next to words like `aws_secret_access_key`.

## Troubleshooting

| You see | Cause | Fix |
|---|---|---|
| `missing environment variables: ...` | A token is not in the environment | Fill `.env`. Without Docker, run `set -a; source .env; set +a` first |
| `OSSDLP_VAULT_KEY is not set` | Keys were not generated | Run `uv run ossdlp keygen >> .env`, then delete the empty key lines |
| `... is a directory; copy ossdlp.example.yaml to ossdlp.yaml` | Docker made a folder because `ossdlp.yaml` was missing | Delete the folder, then `cp ossdlp.example.yaml ossdlp.yaml` |
| Admin channel says `cant_delete_message` | The token's user cannot delete that message | Install the app as an owner or admin, and add that person to the channel |
| Nothing happens in a channel | The bot is not in it, or the channel is `off` | `/invite @OSS-DLP` and check `channels` in `ossdlp.yaml` |
| Restore says `channel_not_found` | The bot could not open a DM with the author | Check the app's Messages tab is on (it is in the manifest) |
| `audit chain BROKEN at row N` | A row was changed or removed after it was written | Keep the database file as evidence and look at row N |
