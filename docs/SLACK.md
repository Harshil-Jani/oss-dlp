# Slack: what the API allows and what OSS-DLP does with it

Legend: **V** = checked against the official Slack page listed, on 2026-12-03.
**U** = not stated by Slack's docs, not tested by us yet.

## Why OSS-DLP deletes and reposts instead of editing

- `chat.update` (https://docs.slack.dev/reference/methods/chat.update), **V**: "Only
  messages posted by the authenticated user are able to be updated using this method."
  and "Bot users may also update the messages they post." So an app cannot rewrite
  someone else's message in place.
- `chat.delete` (https://docs.slack.dev/reference/methods/chat.delete), **V**:
  - "When used with a bot token, this method may delete only messages posted by that bot."
  - "When used with a user token, this method may only delete messages that user themselves
    can delete in Slack."
  - Scope: `chat:write` for both bot and user tokens.
  - Error `cant_delete_message`: "Authenticated user does not have permission to delete this
    message."
  - Error `enterprise_is_restricted`: "The method cannot be called from an Enterprise."
- So the original is deleted with a **workspace owner or admin's user token** and the bot
  posts a masked notice in the same place.

## Who can delete other people's messages

- Permissions by role (https://slack.com/help/articles/201314026), **V**: "Delete other
  people's messages" is ticked only for Owner/admin. No plan restriction is listed on that
  row.
- Edit or delete messages (https://slack.com/help/articles/202395258), **V**:
  - "Owners and admins can also delete members' messages in public channels, private
    channels and group direct messages (DMs) that they're part of."
  - "Who can use this feature?": "Available on all subscriptions."
  - "By default, any member can delete their messages, but owners can restrict this
    permission."

## What this means in practice

| Question | Answer | Status |
|---|---|---|
| Does admin delete work on Free / Pro / Business+? | Slack says the feature is available on all subscriptions | V (help page), U (not tested by us on each plan) |
| Must the admin user be a member of the channel? | Slack's sentence ends "that they're part of"; it is unclear whether that applies to public channels too. Safest: add the admin user to every guarded channel | U |
| Does the owner setting that restricts message deletion also block admins? | Not stated | U |
| Enterprise Grid | `chat.delete` lists `enterprise_is_restricted` and Grid has separate org-level rules | U, untested |
| Does the bot receive events only for channels it is a member of? | The `message.channels` / `message.groups` pages do not say. Slack bots normally only receive messages from conversations they are in; invite the bot to each channel you want guarded | U |
| DMs and group DMs | Not handled in v0 (no `im:history` / `mpim:history` scopes) | by design |
| Files, attachments, canvases | Not scanned in v0; only message text | by design |

## What OSS-DLP does when the delete fails

If `chat.delete` returns an error (for example `cant_delete_message` because the admin user
is not in the channel), OSS-DLP does **not** post "message was removed". It drops the vault
copy, posts the Slack error to the admin channel, and writes an audit row with
`result=delete_failed`.

## Restoring a removed message

`ossdlp slack-restore <vault id> --actor <who> --reason <why>` sends the original
privately to its author as a DM from the bot. It is never reposted in the channel: a bot
cannot post as the author, and a public repost would re-expose the value to everyone.
The author can repost it themselves if it really was safe.

- chat.postMessage (https://docs.slack.dev/reference/methods/chat.postMessage), **V**:
  "provide the user's ID as the `channel` value and a direct message conversation will be
  opened if it isn't open already", with scope `chat:write`. If the app may not open that
  DM it gets `channel_not_found`.
- The manifest enables the App Home Messages tab (read-only) so the DM is visible. Whether
  the DM shows without that setting is **U**.
- Both the unlock and the restore are audited (`vault_unlock`, then `restore`).

## Scopes requested (see `ossdlp/connectors/slack/manifest.yaml`)

| Token | Scope | Why |
|---|---|---|
| Bot | `channels:history` | Receive `message.channels` events (public channels) **V** |
| Bot | `groups:history` | Receive `message.groups` events (private channels) **V** |
| Bot | `chat:write` | Masked repost, `chat.postEphemeral` private note, admin alerts, restore DM **V** |
| User (owner/admin) | `chat:write` | `chat.delete` on other people's messages **V** |
| App-level | `connections:write` | Socket Mode connection (created in app settings, not the manifest) |

Not requested on purpose: `chat:write.public` (the bot must be invited instead),
`users:read`, `channels:read`, DM scopes.
