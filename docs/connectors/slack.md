# Slack connector

**Status: live, early release (v0).** Removes secrets and Indian ID numbers from Slack channels
right after they are posted, and keeps an audit trail.

Tested on a real free Slack workspace: removal in the installing admin's own DM with a masked
notice in its place, alert mode, and the bot's private DM to the author. Not yet tested on a real
workspace: removal in a shared channel in `auto` mode. It uses the same admin-token delete.

## Capabilities

| | |
|---|---|
| Detect | Socket Mode events: new messages, edited messages and thread replies |
| Where | Public and private channels the bot is invited to, plus DMs and group DMs of the admin who installed the app |
| Action on a match | `delete_repost`: delete the message, post a masked notice in its place. In the admin's own DMs the notice is posted as the admin |
| Also | Private note to the poster, notice to the admin channel, encrypted vault copy, audit row |
| Restore | `notify_author`: the original goes back to its author only, by DM from the bot |
| Not covered | DMs the admin is not in, deleting other people's DMs, files, attachments, canvases, messages from before it started |

## Scopes and why each is needed

| Token | Scope | Why |
|---|---|---|
| Bot | `channels:history` | Receive messages in public channels the bot is in |
| Bot | `groups:history` | Receive messages in private channels the bot is in |
| Bot | `chat:write` | Post the masked notice, the private note to the poster, admin alerts and restore DMs |
| Bot | `im:write` | Open the bot's DM with the admin for the rotate-this-key note after a DM removal |
| User (owner or admin) | `chat:write` | Delete other people's messages. In the admin's own DMs, also post the masked notice |
| User (owner or admin) | `im:history` | Receive messages in the admin's DMs, including the self-DM (`message.im` user event) |
| User (owner or admin) | `mpim:history` | Receive messages in group DMs the admin is in (`message.mpim` user event) |
| Bot | `users:read` | Show people's names instead of ids in the dashboard (`users.info`) |
| Bot | `channels:read` | Show `#name` for public channels (`conversations.info`) |
| Bot | `groups:read` | Show `#name` for private channels the bot is in (`conversations.info`) |
| User (owner or admin) | `im:read` | Name the admin's DMs ("Your DM (notes to self)", "DM with ...") in the dashboard and in alerts |
| User (owner or admin) | `mpim:read` | Name the admin's group DMs ("Group DM: ...") |
| App-level | `connections:write` | Open the Socket Mode connection (made in app settings, not the manifest) |

The five `:read` scopes are display only. Without them (for example before reinstalling the
app after a manifest update) everything still works and ids are shown instead of names.

Why a user token? Slack lets a bot token delete only the bot's own messages. A user token can
delete what that person could delete in Slack, and only owners and admins can delete other
people's messages. So the app must be installed by an owner or admin, and that person's token
does the deleting.

Not requested on purpose: `chat:write.public` (the bot must be invited to each channel) and
bot DM scopes.

The user scopes come from the person who clicks Install, so `im:history` reads only that
person's DMs, never everyone's. Install it with the account whose DMs you want guarded, and tell
them.

## Setup

About 15 minutes. You need to be a workspace owner or admin.

### 1. Create the app

1. Open https://api.slack.com/apps and choose **Create New App > From a manifest**.
2. Pick your workspace.
3. Paste [`ossdlp/connectors/slack/manifest.yaml`](../../ossdlp/connectors/slack/manifest.yaml) (YAML tab) and create.

Socket Mode is already on in the manifest.

### 2. Get the tokens

1. **Basic Information > App-Level Tokens > Generate Token and Scopes.** Add `connections:write`. Copy the `xapp-...` value into `SLACK_APP_TOKEN`.
2. **OAuth & Permissions > Install to Workspace.** The person who clicks Install must be an owner or admin.
3. On **OAuth & Permissions**, copy the **Bot User OAuth Token** (`xoxb-...`) into `SLACK_BOT_TOKEN` and the **User OAuth Token** (`xoxp-...`) into `SLACK_ADMIN_USER_TOKEN`.

The admin user token can delete messages anywhere that admin can. Keep it secret.

### 3. Configure

From the repo root:

```bash
./scripts/init.sh
```

`init.sh` writes `.env` with a fresh vault key, HMAC key and admin password (printed once),
and copies `ossdlp.example.yaml` to `ossdlp.yaml`. It never overwrites an existing file.

1. Paste the three tokens into `.env`.
2. Back up `OSSDLP_VAULT_KEY` somewhere safe.
3. Edit `ossdlp.yaml` (see [Config](#config)).

### 4. Invite the bot and the admin

1. In each channel to guard, and in the admin channel, run `/invite @OSS-DLP`.
2. Add the admin who installed the app to each guarded channel too.

Slack's help says owners and admins can delete messages in channels "that they're part of".
Being a member is the safe choice.

### 5. Run

With Docker, from the repo root (full server guide: [DEPLOY.md](../DEPLOY.md)):

```bash
docker compose --profile slack up -d
docker compose logs -f slack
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

### Demo on your own: the self-DM test

No channel or second person needed. Tested on a free Slack workspace.

1. Install the app as yourself (steps 1 and 2). Your user token now reads your own DMs.
2. Run OSS-DLP (step 5). `admin_channel` can stay empty for this test.
3. In Slack, open your own DM (your name in the sidebar, "notes to self").
4. Paste a fake AWS key: `AKIA` followed by 16 characters from `A-Z` and `2-7`.
5. Within a second or two:
    - your message disappears;
    - in its place, posted as you: `` [OSS-DLP] Removed: this message contained an AWS key `AKIA****WXYZ`. The original is locked in the vault. ``
    - the OSS-DLP app sends you a DM (its Messages tab) with what to do, for example deactivate the key in IAM;
    - `ossdlp audit export` shows a `remove` row with the masked key and `dm` in the detail.

If nothing happens, check the log for `admin user U...` and that the manifest you installed
has `user_events: message.im` and the `im:history` user scope. After changing scopes, reinstall
the app so the new user token carries them.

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
dms: auto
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
| `dms` | `auto` | DMs and group DMs of the admin who installed the app. `auto`: the admin's own messages are removed, messages from other people only alert. `alert`: everything only alerts. `off`: DMs are ignored |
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
3. **Notice.** The bot posts a notice in the same place (same thread for replies), for example
   `` @asha's message was removed: it contained an AWS key `AKIA****WXYZ`. ``
   Only the masked value is shown. The rest of the message is not reposted.
4. **Private note.** Only the poster sees it. It names what was found, says what to do (for
   example, deactivate the AWS key in IAM and create a new one), and says the original is kept
   encrypted for the set number of days.
5. **Admin notice.** The admin channel gets who, where, what, and the vault ID.
6. **Audit.** One row per finding: masked value plus a keyed fingerprint, never the raw value.

### In DMs and group DMs

The app hears DMs only through the installing admin's user token, so these are DMs the admin
is in.

- **The admin's own message, high-confidence match** (`dms: auto`): vault, delete with the admin
  token, then the masked notice is posted in the same conversation **as the admin** (the bot is
  not in the admin's DMs), for example
  `` [OSS-DLP] Removed: this message contained an AWS key `AKIA****WXYZ`. The original is locked in the vault. ``
  The bot then DMs the admin the rotate-this-key note. The admin channel, if set, gets a removal
  notice that does not link the conversation. Audit rows are the same as for channels, with `dm`
  in the detail.
- **A message from someone else** (someone DMing the admin): that is their private conversation,
  so v0 never deletes it. It only alerts the admin channel with the sender, the masked value and
  the message timestamp.
- **No loops.** Every message posted as the admin starts with `[OSS-DLP]`, and its timestamp is
  stored. Both are skipped when Slack sends them back. The `[OSS-DLP]` prefix is only trusted on
  the admin's own messages, so someone else cannot use it to dodge the scan.

If the delete fails, nothing is announced as removed. The vault copy is dropped, the admin channel
gets the Slack error, and the audit row says `delete_failed`.

Edits count. If someone edits a clean message to add a key, it is removed and the notice says
"edited message".

Low-confidence matches, and every match in an `alert` channel, only post an admin alert. Nothing
is deleted. The alert reads like this, with a link to the message (`chat.getPermalink`, no
scope needed; for DMs the link is fetched with the admin's token, since the bot is not in them):

```text
@Harshil Jani posted a GitHub token `ghp_****gU9e` in your DM (notes to self). Alert mode: nothing was deleted. Open message
@Asha posted an AWS key `AKIA****WXYZ` in #eng. Low confidence, so nothing was deleted. Open message
```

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

With Docker, put `docker compose exec admin` in front of any `ossdlp` command
(`exec slack` for `slack-restore`). The container is read-only, so run `audit export` without
`--out` and redirect on the host: `docker compose exec admin ossdlp audit export > audit.csv`.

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
4. **Channels, the admin's DMs, text only.** DMs the admin is not in are never seen. Other people's DMs to the admin only alert. No files, attachments or canvases.
5. **Tested on a free workspace only,** and channel removal in `auto` mode is not yet tested there. Paid plans and Enterprise Grid are untested. Slack's help says admin delete is available on all plans. On Enterprise Grid, Slack can refuse deletes with `enterprise_is_restricted`.

Also by design:

- A bare 12-digit number or an ungrouped card number with no context word only alerts the admin.
- Stripe test keys are ignored. AWS secret keys are only caught next to words like `aws_secret_access_key`.

## Troubleshooting

| You see | Cause | Fix |
|---|---|---|
| `missing environment variables: ...` | A token is not in the environment | Fill `.env`. Without Docker, run `set -a; source .env; set +a` first |
| `OSSDLP_VAULT_KEY is not set` | Keys were not generated | Run `./scripts/init.sh` on a fresh folder, or add the keys from `ossdlp keygen` |
| `... is a directory; copy ossdlp.example.yaml to ossdlp.yaml` | Docker made a folder because `ossdlp.yaml` was missing | Delete the folder, then `cp ossdlp.example.yaml ossdlp.yaml` |
| Admin channel says `cant_delete_message` | The token's user cannot delete that message | Install the app as an owner or admin, and add that person to the channel |
| Nothing happens in a channel | The bot is not in it, or the channel is `off` | `/invite @OSS-DLP` and check `channels` in `ossdlp.yaml` |
| Self-DM test does nothing | The installed app has no `message.im` user event or `im:history` user scope, or was not reinstalled after the manifest changed | Update the manifest, reinstall, copy the new `xoxp-...` token into `.env` |
| Restore says `channel_not_found` | The bot could not open a DM with the author | Check the app's Messages tab is on (it is in the manifest) |
| `audit chain BROKEN at row N` | A row was changed or removed after it was written | Keep the database file as evidence and look at row N |
