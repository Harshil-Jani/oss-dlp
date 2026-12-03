# Telegram connector

**Status: live, early release.** In groups where the bot is an admin, it deletes a message that
contains a secret or an ID number and posts a masked notice in its place.

Tested in a real Telegram group: the message was deleted and the notice posted. The private note
to the author only arrives once that person has sent `/start` to the bot.

## Capabilities

| | |
|---|---|
| Detect | `poll`: long polling with `getUpdates` (new messages and edited messages). No public URL |
| Where | Groups and supergroups where the bot is an admin, including forum topics and captions on photos, videos and files |
| Action on a match | `delete_notice`: delete the message, post a masked notice in the same chat or topic |
| Also | A private note to the author with what to rotate (only if they have started a chat with the bot), a notice to the admin chat, encrypted vault copy, audit row |
| Restore | Not supported yet. Unlock in the dashboard or with `ossdlp vault unlock` still works |
| Not covered | Private chats between other people, channels, messages older than 48 hours, files themselves (only their captions), messages sent before the bot started |

## Permissions and why each is needed

| Token or role | Scope or permission | Why |
|---|---|---|
| Bot token | (from @BotFather) | Read group messages and send notices |
| Group admin right | Delete messages | Telegram lets a bot delete other people's messages only as an admin with this right |
| Group admin | (being an admin at all) | Admin bots receive every message, even with privacy mode on. A non-admin bot with privacy mode on only sees commands and replies to it |

Nothing else is needed. The bot does not need the right to ban users, pin, or invite.

## Setup

About 10 minutes.

### 1. Create the bot

1. In Telegram, open **@BotFather** and send `/newbot`. Pick a name and a username.
2. Copy the token it gives you into `.env` as `TELEGRAM_BOT_TOKEN`.
3. Add the bot to your group.
4. Make it an admin: group settings, **Administrators**, **Add admin**, pick the bot, and turn on
   **Delete messages**. Other rights can stay off.

### 2. Configure

Edit the `telegram:` section in `ossdlp.yaml` (`init.sh` copies it from the example):

```yaml
telegram:
  mode: auto            # auto | alert | off, for every group the bot is in
  admin_chat: null      # chat id for alerts and removal notices, or null
  chats:                # per-chat overrides, keyed by chat id
    "-1001234567890": alert
```

The `vault_expiry_days` key at the top of the file applies to Telegram too.

### 3. Run

With Docker, from the repo root (server guide: [DEPLOY.md](../DEPLOY.md)):

```bash
docker compose --profile telegram up -d
docker compose logs -f telegram
```

Without Docker:

```bash
set -a; source .env; set +a
uv run ossdlp telegram --config ossdlp.yaml
```

The log should show `telegram bot @<username> (id ...), default mode auto`.

### 4. Test

Post `AKIA` followed by 16 characters from `A-Z` and `2-7` in the group. The message should
disappear and this should appear in its place:

```text
[OSS-DLP] Removed a message from Asha: it contained an AWS key AKIA****WXYZ.
```

## Config

### Environment

| Key | Required | What it is |
|---|---|---|
| `TELEGRAM_BOT_TOKEN` | Yes | Bot token from @BotFather |
| `OSSDLP_VAULT_KEY` | Yes | Vault encryption key (`ossdlp keygen`) |
| `OSSDLP_HMAC_KEY` | Yes | Fingerprint secret (`ossdlp keygen`) |
| `OSSDLP_DB_PATH` | No | SQLite file, shared with the other connectors |

### Config file

| Key | Default | What it does |
|---|---|---|
| `telegram.mode` | `auto` | `auto`: high-confidence finds are removed, low-confidence finds alert. `alert`: everything only alerts. `off`: ignored |
| `telegram.admin_chat` | none | Chat id for alerts and removal notices. If empty, alerts are only written to the audit log |
| `telegram.chats` | empty | Mode per chat id. Quote ids, write `"off"` in quotes |

To find a chat id: add the bot, post a message, and look for `chat_id` in the OSS-DLP log, or
in the dashboard Connectors card under "Chats seen" once something has been found there.

## Actions

For a high-confidence find in an `auto` chat, in this order:

1. **Vault.** The full message is encrypted and stored.
2. **Delete.** `deleteMessage` with the bot.
3. **Notice.** In the same chat, in the same forum topic if there is one:
   `[OSS-DLP] Removed a message from <first name>: it contained an AWS key AKIA****WXYZ.`
4. **Private note.** The bot messages the author what to rotate. Telegram only lets a bot
   message people who have started a chat with it; for anyone else this step is skipped and
   logged (`dm_skipped` in the audit row).
5. **Admin chat.** If `admin_chat` is set, it gets who, which chat, what, and the vault id.
6. **Audit.** One row per finding: `tool = telegram`, `workspace` and `channel` = chat id,
   masked value plus keyed fingerprint, never the raw value.

If the delete fails (the bot is not an admin with Delete messages, or the message is older than
48 hours), nothing is announced as removed. The vault copy is dropped, the admin chat (if set)
gets Telegram's error, and the audit row says `delete_failed`.

Edits count: an edit that adds a secret is handled like a new message. Each (chat, message,
edit time) is handled once, even if Telegram sends the update again.

Low-confidence finds, and every find in an `alert` chat, post only to the admin chat, with an
"Open message" link for supergroups. With no admin chat set, nothing is posted.

## Limits

1. **Acts after posting.** People in the group can see the message for a moment.
2. **Needs admin with Delete messages.** Without it, every removal fails and is reported.
3. **48 hours.** Telegram does not let bots delete messages older than that.
4. **Groups only.** Private chats between people and channels are not covered.

By design:

- The private note goes only to authors who have sent `/start` to the bot.
- Messages from other bots are never seen (Telegram does not deliver them to bots).
- Restore from the vault is not available for Telegram yet.

## Troubleshooting

| You see | Cause | Fix |
|---|---|---|
| `missing environment variable: TELEGRAM_BOT_TOKEN` | Token not in the environment | Put it in `.env`, then `set -a; source .env; set +a` |
| `409 Conflict: another poller or a webhook is active for this bot` | Another copy is running, or a webhook is set | Stop the other copy, or delete the webhook (`deleteWebhook`) |
| Admin chat says `message can't be deleted` | Older than 48 hours, or the bot lacks Delete messages | Make the bot an admin with Delete messages |
| Nothing happens in a group | The bot is not an admin (privacy mode hides messages) or the chat is `off` | Make it an admin; check `telegram.chats` |
| `dm_skipped` in the audit log | The author never started a chat with the bot | Ask people to open the bot and press Start once |
