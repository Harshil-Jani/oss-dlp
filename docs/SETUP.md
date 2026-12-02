# Setup: OSS-DLP for Slack

Time: about 15 minutes. You need to be a **workspace owner or admin** (see
[connectors/slack.md](connectors/slack.md) for why).

## 1. Create the Slack app from the manifest

1. Open https://api.slack.com/apps and choose **Create New App > From a manifest**.
2. Pick your workspace.
3. Paste the contents of `ossdlp/connectors/slack/manifest.yaml` (YAML tab) and create.
4. Review the scopes: bot `channels:history`, `groups:history`, `chat:write`, `im:write`;
   user `chat:write`, `im:history`, `mpim:history`. User events `message.im` and
   `message.mpim` are subscribed. Socket Mode is already on.

The user scopes belong to whoever clicks Install: `im:history` and `mpim:history` let the app
read that person's DMs and group DMs (and nobody else's), so it can guard them. If you already
created the app from an older manifest, paste the new one under *App Manifest* and reinstall
the app, then copy the new user token.

## 2. Get the three tokens

1. **App-level token** (Socket Mode): *Basic Information > App-Level Tokens > Generate
   Token and Scopes*, add scope `connections:write`. Copy the `xapp-...` value into
   `SLACK_APP_TOKEN`.
2. **Install the app**: *OAuth & Permissions > Install to Workspace*. The person who clicks
   Install must be a workspace owner or admin, because their user token is the one that
   deletes messages.
3. After install, on *OAuth & Permissions* copy:
   - **Bot User OAuth Token** (`xoxb-...`) into `SLACK_BOT_TOKEN`
   - **User OAuth Token** (`xoxp-...`) into `SLACK_ADMIN_USER_TOKEN`

Treat these tokens like passwords. The admin user token can delete messages anywhere that
admin can.

## 3. Configure

```bash
cp .env.example .env               # paste the three tokens
uv run ossdlp keygen >> .env       # or: docker run --rm oss-dlp:local keygen >> .env
cp ossdlp.example.yaml ossdlp.yaml # set admin_channel and any per-channel modes
```

Then remove the empty `OSSDLP_VAULT_KEY=` / `OSSDLP_HMAC_KEY=` lines that came from
`.env.example`, so only the generated values remain. Keep a backup of `OSSDLP_VAULT_KEY`
somewhere safe: without it, vault entries cannot be read.

## 4. Invite the bot (and the admin user) to channels

In each channel to guard, and in the admin channel, run `/invite @OSS-DLP`.

Also make sure the admin user who installed the app is a member of each guarded channel.
Slack's help says owners and admins can delete members' messages in channels "that they're
part of"; whether that applies to public channels is not stated (see connectors/slack.md).

## 5. Run

With Docker (one command, from the repo root):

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

The log should show `bot user U..., admin user U..., workspace T...` and
`starting Socket Mode`.

## 6. Try it

### On your own (self-DM, no channel needed)

1. Open your own DM in Slack (your name in the sidebar).
2. Paste `AKIA` followed by 16 characters from `A-Z` and `2-7`.
3. Your message is deleted and replaced, posted as you, by
   `[OSS-DLP] Removed: this message contained an AWS key ... The original is locked in the vault.`
4. The OSS-DLP app DMs you what to do next.
5. `ossdlp audit export` shows the `remove` row (masked value, `dm` in the detail).

### In a channel

Post a fake key in a guarded channel, for example a string made of `AKIA` followed by 16
characters from `A-Z` and `2-7`. Within a second or two the message should disappear, a
masked notice should appear in its place, you should get a private note, and the admin
channel should get a removal notice.

Check the audit trail:

```bash
docker compose -f deploy/docker-compose.yml exec slack ossdlp audit export
docker compose -f deploy/docker-compose.yml exec slack ossdlp audit verify
```

## Day to day

| Task | Command |
|---|---|
| Scan some text | `ossdlp scan "text"` |
| Export the audit log | `ossdlp audit export --out audit.csv` |
| Check the audit log was not altered | `ossdlp audit verify` |
| Purge expired originals now (also runs hourly) | `ossdlp vault purge` |
| Read one removed original | `ossdlp vault unlock <vault id> --actor you@example.com --reason "ticket 123"` |
| Give a removed original back to its author (private DM, never public) | `ossdlp slack-restore <vault id> --actor you@example.com --reason "false positive"` |

Every unlock attempt, allowed or refused, and every restore is written to the audit log.
