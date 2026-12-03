# Troubleshooting

Find what you see in the tables below. Most problems show up as one line in the log:

```bash
docker compose logs -f slack telegram
```

After you change `.env`, run `docker compose --profile slack --profile telegram up -d` again
(leave out the profiles you do not use). After you change `ossdlp.yaml`, restart the connector,
for example `docker compose restart slack`.

## Check these first

Most "nothing happens" reports come down to one of these:

1. **The bot is not in the channel.** Slack only sends the bot messages from channels it was
   invited to. Run `/invite @OSS-DLP` in each channel to guard, and in the admin channel.
2. **The admin is not in the channel.** The owner or admin who installed the Slack app must be
   a member of each guarded channel. Slack lets owners and admins delete messages in channels
   they are part of.
3. **The Telegram bot is not an admin with Delete messages.** Without admin rights the bot does
   not even see normal messages (privacy mode). Without the Delete messages right, every
   removal fails.
4. **The channel or chat is in `alert` or `off` mode.** In `alert` mode nothing is deleted, by
   design. Check `mode`, `channels` and `telegram.chats` in `ossdlp.yaml`.
5. **The Telegram author never pressed Start.** The bot can only send its private note to
   people who have sent `/start` to it. The group notice still works.

## Starting up

| You see | Cause | Fix |
|---|---|---|
| `docker compose pull` stops with `denied` | The OSS-DLP image is not published yet | Skip `pull`. `docker compose --profile slack up -d` (with your profiles) builds the image from your copy of the code |
| `bind source path does not exist: .../ossdlp.yaml` | `ossdlp.yaml` is missing | Run `./scripts/init.sh` or `cp ossdlp.example.yaml ossdlp.yaml` |
| `... is a directory; copy ossdlp.example.yaml to ossdlp.yaml` | Docker made a folder because `ossdlp.yaml` was missing | Delete the folder, then `cp ossdlp.example.yaml ossdlp.yaml` |
| `error: OSSDLP_VAULT_KEY is not set` | Keys were not generated | Run `./scripts/init.sh` on a fresh folder, or add the keys from `ossdlp keygen` |
| `unknown config keys: ...` | A typo in `ossdlp.yaml` | Fix the key name. Every valid key is listed in [Connect Slack](connectors/slack.md#config) |
| A service says `unhealthy` in `docker compose ps` | The connector lost its connection, or a token is wrong | Read `docker compose logs <service>` for the error line |

## Slack

| You see | Cause | Fix |
|---|---|---|
| `error: missing environment variables: SLACK_...` | A token is not in `.env` | Fill the Slack tokens in `.env`, then `up -d`. Without Docker, run `set -a; source .env; set +a` first |
| `error: Slack rejected SLACK_APP_TOKEN: invalid_auth` | The app-level token is wrong or was revoked | Make a new app-level token with `connections:write` |
| `error: Slack rejected SLACK_BOT_TOKEN: invalid_auth` | The bot token is wrong or was revoked | Copy the Bot User OAuth Token again from **OAuth & Permissions** |
| Nothing happens in a channel | The bot is not in it, or the channel is `off` | `/invite @OSS-DLP` and check `channels` in `ossdlp.yaml` |
| Admin channel says `cant_delete_message` | The token's user cannot delete that message | Install the app as an owner or admin, and add that person to the channel |
| No alerts in the admin channel | `admin_channel` is empty or wrong, or the bot is not in that channel | Set the channel ID in `ossdlp.yaml`, invite the bot, restart the connector |
| Self-DM test does nothing | The installed app has no `message.im` user event or `im:history` user scope, or was not reinstalled after the manifest changed | Update the manifest, reinstall, copy the new `xoxp-...` token into `.env` |
| The dashboard shows ids instead of names | The app was installed before the display scopes were added | Reinstall the app from the current manifest and copy the new tokens into `.env` |
| Restore says `channel_not_found` | The bot could not open a DM with the author | Check the app's Messages tab is on (it is in the manifest) |
| Deletes fail with `enterprise_is_restricted` | Slack on Enterprise Grid can refuse deletes. Enterprise Grid is untested | Open an issue with the log line |

## Telegram

| You see | Cause | Fix |
|---|---|---|
| `error: missing environment variable: TELEGRAM_BOT_TOKEN` | Token not in `.env` | Put it in `.env`, then `up -d` again |
| `error: Telegram rejected TELEGRAM_BOT_TOKEN: 401 Unauthorized` | The token is wrong or was revoked | Copy the token again from @BotFather |
| `409 Conflict: another poller or a webhook is active for this bot` | Another copy of the bot is running, or a webhook is set | Run one copy only, or delete the webhook (`deleteWebhook`) |
| Nothing happens in a group | The bot is not an admin (privacy mode hides messages), or the chat is `off` | Make it an admin with Delete messages; check `telegram.chats` |
| Admin chat says `message can't be deleted` | The message is older than 48 hours, or the bot lacks Delete messages | Make the bot an admin with Delete messages |
| `dm_skipped` in the audit log | The author never started a chat with the bot | Ask people to open the bot and press Start once |
| No alerts in the admin chat | `telegram.admin_chat` is empty or wrong | Find the id in the log line `seeing chat_id ...`, put it in quotes in `ossdlp.yaml`, restart the connector |

## Dashboard

| You see | Cause | Fix |
|---|---|---|
| The page does not load from your laptop | The dashboard only listens on the server's `127.0.0.1` | Use an SSH tunnel: `ssh -L 8787:127.0.0.1:8787 you@server` |
| `400 Invalid host header` in the browser | The host name is not allowed | Add your host name to `OSSDLP_ALLOWED_HOSTS` in `.env` |
| Login lockout hits everyone at once | Behind a proxy, every login looks like it comes from one address | Set `FORWARDED_ALLOW_IPS=*` in `.env` |
| Everyone is signed out | Sessions live in memory, so a restart of the admin signs everyone out | Sign in again |

## Audit log

| You see | Cause | Fix |
|---|---|---|
| `audit chain BROKEN at row N` | A row was changed or removed after it was written | Keep the database file as evidence and look at row N |

## Still stuck?

[Open an issue](https://github.com/Harshil-Jani/oss-dlp/issues) with the log line you see. Remove
tokens and keys from anything you paste.
