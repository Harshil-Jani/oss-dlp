# Set up OSS-DLP for your company

This guide takes you from nothing to a running OSS-DLP that guards your Slack, and Telegram if
you use it. Follow the steps in order. Each step says how long it usually takes.

## What you need

| | |
|---|---|
| A Slack owner or admin | The person who installs the Slack app must be a workspace owner or admin. Only they can delete other people's messages, so their token does the deleting |
| A Linux server or VM | With Docker Engine 24+ and Docker Compose v2.24 or newer. 1 vCPU, 1 GB RAM and 10 GB disk is enough. Ubuntu 22.04 or 24.04 is what the guides use |
| Time | 30 to 60 minutes |
| Telegram (optional) | A group where you can add a bot as an admin |

You do **not** need a public URL, a domain or any open ports. Slack is reached over Socket Mode
and Telegram over long polling. Both are outbound connections from your server. The dashboard
stays on the server's own loopback address, and you reach it through an SSH tunnel.

## The plan

| Step | What you do | Time |
|---|---|---|
| 1 | [Install on the server](#1-install-on-the-server) | 15 min |
| 2 | [Connect Slack](#2-connect-slack) | 15 min |
| 3 | [Connect Telegram (optional)](#3-connect-telegram-optional) | 10 min |
| 4 | [Invite the bot](#4-invite-the-bot) | 5 min |
| 5 | [Test with a fake key](#5-test-with-a-fake-key) | 5 min |
| 6 | [Open the dashboard](#6-open-the-dashboard) | 5 min |

Then run it in alert mode for a week (see [First week: alert mode](#first-week-alert-mode)) and
work through the [handover checklist](#handover-checklist).

## 1. Install on the server

About 15 minutes.

Install Docker, if the server does not have it yet:

```bash
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker "$USER"
```

Log out and back in, then check the Compose version. It must be v2.24 or newer:

```bash
docker compose version
```

Get OSS-DLP and create your keys:

```bash
git clone https://github.com/Harshil-Jani/oss-dlp.git
cd oss-dlp
./scripts/init.sh
```

`init.sh` creates two files and never overwrites one that already exists:

- `.env` holds your secrets: a new vault key, a new HMAC key and the dashboard password.
- `ossdlp.yaml` holds your settings, copied from `ossdlp.example.yaml`.

It prints the dashboard password once. Do these two things now:

1. Save the dashboard password in your password manager.
2. Open `.env` and copy the `OSSDLP_VAULT_KEY` line into your password manager too. Without this
   key, the removed messages in the vault can never be read, by you or anyone else.

More detail on server sizing, HTTPS and upgrades: [Install on a server](DEPLOY.md).

## 2. Connect Slack

About 15 minutes. The person who does this must be a Slack workspace owner or admin.

### Create the app

1. Open https://api.slack.com/apps and choose **Create New App**, then **From a manifest**.
2. Pick your workspace.
3. Paste the contents of [`manifest.yaml`](../ossdlp/connectors/slack/manifest.yaml) and create the app.

### Get the three tokens

1. Go to **Basic Information**, then **App-Level Tokens**, then **Generate Token and Scopes**.
   Add the scope `connections:write`. Copy the token that starts with `xapp-`.
2. Go to **OAuth & Permissions** and click **Install to Workspace**. A workspace owner or admin
   must click it.
3. On the same page, copy the **Bot User OAuth Token** (starts with `xoxb-`) and the
   **User OAuth Token** (starts with `xoxp-`).

Open `.env` on the server and fill in these three lines (they are already there, empty):

```bash
SLACK_APP_TOKEN=xapp-...
SLACK_BOT_TOKEN=xoxb-...
SLACK_ADMIN_USER_TOKEN=xoxp-...
```

Treat all three like passwords. The `xoxp-` token can delete messages anywhere its owner can.

The `xoxp-` token also lets OSS-DLP read the installing admin's own DMs, so it can guard them.
It never reads anyone else's DMs. Tell the person who installs the app.

### Make an admin channel

OSS-DLP posts its alerts and removal notices to one channel. Create a private channel for it,
for example `#dlp-alerts`, and add the people who will watch it.

Find its ID: right-click the channel, choose **View channel details**, and the channel ID is at
the bottom. It looks like `C0123ABCDEF`.

While you are in Slack, also create a channel for testing, for example `#dlp-test`, and note
its ID.

### Set your settings

Open `ossdlp.yaml` on the server and make it look like this, with your own channel IDs:

```yaml
mode: alert
admin_channel: C0123ABCDEF    # your #dlp-alerts channel
vault_expiry_days: 7
restore: notify_author
dms: alert
channels:
  C0456GHIJKL: auto           # your #dlp-test channel
telegram:
  mode: alert
  admin_chat: null
  chats: {}
```

What this does:

- `mode: alert` means that for now OSS-DLP only reports what it finds to `#dlp-alerts`. Nothing
  is deleted. See [First week: alert mode](#first-week-alert-mode).
- `channels` sets `#dlp-test` to `auto`, so you can see a real removal in step 5.
- Remove the sample channel IDs that came from the example file (`C0123SUPPORT`, `C0123RANDOM`).

Every setting is explained in [Connect Slack](connectors/slack.md#config).

### Start it

```bash
docker compose --profile slack up -d
docker compose logs -f slack
```

The first start can take a few minutes if Docker has to build the image. The log should show
`starting Socket Mode`. Press Ctrl+C to stop following the log. OSS-DLP keeps running.

If the log shows an error instead, see [Troubleshooting](TROUBLESHOOTING.md).

## 3. Connect Telegram (optional)

About 10 minutes. Skip this step if you only use Slack.

1. In Telegram, open **@BotFather** and send `/newbot`. Pick a name and a username.
2. Copy the token it gives you into `.env` as `TELEGRAM_BOT_TOKEN`.
3. Add the bot to each group you want to guard.
4. Make it an admin in each group: group settings, **Administrators**, **Add admin**, pick the
   bot, and turn on **Delete messages**. Other rights can stay off.

Start the Telegram connector next to Slack:

```bash
docker compose --profile slack --profile telegram up -d
docker compose logs -f telegram
```

The log should show `telegram bot @yourbot`.

For alerts, make a small private group (for example "DLP alerts"), add the bot as an admin, and
post any message there. The log shows a line like `seeing chat_id -1001234567890 (supergroup)`.
Put that number in `ossdlp.yaml`:

```yaml
telegram:
  mode: alert
  admin_chat: "-1001234567890"
  chats: {}
```

Then restart the connector so it reads the change:

```bash
docker compose restart telegram
```

More detail: [Connect Telegram](connectors/telegram.md).

## 4. Invite the bot

About 5 minutes.

In Slack, run this in `#dlp-alerts`, in `#dlp-test`, and in every channel you want guarded:

```text
/invite @OSS-DLP
```

The bot only sees channels it has been invited to. Also make sure the admin who installed the
app is a member of each of those channels. Slack lets owners and admins delete messages in
channels they are part of.

In Telegram, ask your team to open the bot and press **Start** (or send `/start`) once. The bot
can only send its private "rotate this key" note to people who have done this. The notice in the
group works for everyone either way.

## 5. Test with a fake key

About 5 minutes. Use a value that only looks real:

- A fake AWS key: `AKIA` followed by 16 characters from `A-Z` and `2-7`, for example
  `AKIAZ7QW3RTY5UOP2MNB`.
- A fake PAN: `ABCPE1234F`.

Post one in `#dlp-test` (set to `auto`). Within a second or two:

1. Your message disappears.
2. A notice with the value masked takes its place.
3. You get a private note that says what to rotate.
4. `#dlp-alerts` gets a removal notice.

Now post one in any other guarded channel (still in `alert` mode). Nothing is deleted.
`#dlp-alerts` gets an alert that says "Alert mode: nothing was deleted."

In Telegram (also in `alert` mode), a test post gives an alert in your admin chat and nothing
is deleted. To see a removal there, set one test group to `auto` under `telegram.chats` and run
`docker compose restart telegram`.

If nothing happens, see [Troubleshooting](TROUBLESHOOTING.md).

## 6. Open the dashboard

About 5 minutes. The dashboard runs on the server at `127.0.0.1:8787` and is not reachable from
outside. From your laptop, open an SSH tunnel:

```bash
ssh -L 8787:127.0.0.1:8787 you@your-server
```

Then open http://127.0.0.1:8787 on your laptop and sign in with the dashboard password from
step 1. Your test finds should be on the Overview and Findings screens.

What each screen does: [Use the dashboard](ADMIN.md). To give the dashboard its own web address
with HTTPS: [Install on a server](DEPLOY.md#5-https-for-the-dashboard-optional).

## First week: alert mode

We recommend one week in `alert` mode before you let OSS-DLP delete anything.

During that week:

- Watch `#dlp-alerts` (and the Telegram admin chat). Every alert shows the person, the channel
  and the masked value.
- Look at the Findings screen in the dashboard. Check that what it flags is really a secret or
  an ID number in your team's normal messages.
- Tell your team what is coming: messages with keys or ID numbers will be removed and the poster
  will get a private note.

When you are happy, change these settings in `ossdlp.yaml` from `alert` to `auto`, and leave
the rest of the file as it is:

```yaml
mode: auto
dms: auto
telegram:
  mode: auto
```

Keep any channel that should only alert listed under `channels` as `alert`. Then restart the
connectors:

```bash
docker compose restart slack telegram
```

Leave out `telegram` if you did not set it up. In `auto` mode, finds that OSS-DLP is not sure
about still only alert. It deletes only when it is sure. See [What it detects](DETECTION.md).

## Handover checklist

Before you call it done, make sure each of these is true:

- [ ] **The vault key is backed up.** `OSSDLP_VAULT_KEY` from `.env` is in a password manager,
  away from the server. Without it the vault cannot be read, and no one can recover it.
- [ ] **The dashboard password is stored** in the same password manager
  (`OSSDLP_ADMIN_PASSWORD` in `.env`).
- [ ] **Backups run every day.** Set up the backup command from
  [Install on a server](DEPLOY.md#6-backups) in `crontab`, and copy the backup folder off the
  server.
- [ ] **Someone watches the admin channel.** Write down who reads `#dlp-alerts` (and the
  Telegram admin chat), and who covers when they are away.
- [ ] **The team knows.** People know what the bot does, and Telegram users have pressed Start
  on the bot.
- [ ] **A date is set to switch to `auto`,** about one week after the start.

## Want it done for you?

The maintainer can set OSS-DLP up on your server, connect your tools and keep it running, as
paid work. The code stays the same free code.

- Open an issue titled **Deploy for my team**: [new issue](https://github.com/Harshil-Jani/oss-dlp/issues/new?title=Deploy%20for%20my%20team).
- Or reach out through the [GitHub Sponsors page](https://github.com/sponsors/Harshil-Jani).
