# <Tool> connector

<!--
How to use this template:
1. Copy it to docs/connectors/<tool>.md.
2. Fill every section. Delete these comments.
3. Write for a support head, not an engineer: short lines, numbered steps, no jargon the
   reader would not use. Explain every acronym or remove it.
4. Every claim must match the code. Copy commands and config keys from the code, never invent one.
5. If you have not tested something, say "not yet tested". Do not claim it meets any law or standard.
6. No em dashes.
-->

**Status: live | beta | planned.** One sentence: what this connector does on a match.

## Capabilities

| | |
|---|---|
| Detect | How it sees content: `webhook`, `socket`, `poll` or `client_side`, and which events |
| Where | Which parts of the tool it covers (channels, tickets, comments, emails, ...) |
| Action on a match | One of `delete_repost`, `redact_in_place`, `quarantine`, `block_pre_send`, `alert_only`, in plain words |
| Also | Notes to the poster, admin alerts, vault copy, audit row |
| Restore | What restore means in this tool, or "not supported" |
| Not covered | What it does not see or cannot do |

## Permissions and why each is needed

| Token or role | Scope or permission | Why |
|---|---|---|
| | | One line per scope. If you cannot say why, do not request it |

List scopes you chose not to request, and why.

## Setup

Time: about N minutes (only if you timed it). Who must do it (role in the tool).

### 1. Create the app or API credentials

1. Step
2. Step

### 2. Configure

```bash
# copied from the code
```

### 3. Run

```bash
# copied from the code
```

What a healthy start looks like in the log.

### 4. Test

One safe test that shows the action working. Describe the shape of a fake secret; do not paste
a real-looking key.

## Config

### Environment

| Key | Required | What it is |
|---|---|---|
| | | |

### Config file

| Key | Default | What it does |
|---|---|---|
| | | |

## Actions

What happens on a match, in order:

1. Step
2. Step

What happens when a step fails. What the poster sees. What the admin sees. What the audit log
records (masked value and fingerprint, never the raw value).

## Limits

1. Limit, in one line
2. Limit, in one line

Keep it to five. Put "by design" choices under a separate list.

## Troubleshooting

| You see | Cause | Fix |
|---|---|---|
| Exact error text from the code | | |
