# Admin dashboard

`ossdlp serve` runs the admin API and the dashboard in one process, on
**http://127.0.0.1:8787** by default. It reads the same SQLite store as the Slack connector,
so both can run side by side.

## Run it

If you set up with Docker ([Start here](START.md)), the dashboard is already running as the
`admin` service. The steps below are for running it without Docker.

```bash
# once: build the UI (needs Node 20.19+ or 22.12+)
cd admin && npm ci && npm run build && cd ..

# set a password (12+ characters). `ossdlp keygen` prints one.
echo "OSSDLP_ADMIN_PASSWORD=..." >> .env

set -a; source .env; set +a
uv run ossdlp serve --config ossdlp.yaml
```

Open http://127.0.0.1:8787 and sign in with `OSSDLP_ADMIN_PASSWORD`.

If `OSSDLP_ADMIN_PASSWORD` is not set, `serve` makes a random one for that run and prints it
once to the terminal. It changes on every restart, so set it in `.env` for anything but a
quick look.

With Docker, `docker compose --profile slack --profile telegram up -d` starts the dashboard
with the connectors (`--profile admin` for the dashboard alone). It is published on the host's loopback only
(`127.0.0.1:8787`). For HTTPS behind a reverse proxy, see [DEPLOY.md](DEPLOY.md#5-https-for-the-dashboard-optional).

| Option | Default | What it does |
|---|---|---|
| `--host` | `127.0.0.1` | Bind address. Anything other than localhost prints a warning |
| `--port` | `8787` | Port |
| `--config` | `$OSSDLP_CONFIG` or `ossdlp.yaml` | Config shown on the Settings screen and used by restore |
| `OSSDLP_ALLOWED_HOSTS` | empty | Extra host names to accept (comma separated), for a reverse proxy |
| `FORWARDED_ALLOW_IPS` | `127.0.0.1` | Proxies whose `X-Forwarded-*` headers are trusted (uvicorn). Behind a proxy in Docker set `*`, so the cookie is `Secure` and the lockout sees real client addresses |

## Screens

| Screen | What it shows |
|---|---|
| Overview | Pick 7, 14, 30 or 90 days. Findings, removed, alerts, failed actions (each with the change against the previous period of the same length and a Slack / Telegram split) and vault entries; findings per day stacked by connector; connectors at a glance; what leaked by type; recent findings; audit chain status. Days are IST calendar days |
| Findings | Every removal and alert, masked. Type chips with counts, a tool switch, search (names too), more filters (channel, user, dates), export CSV. Click a row for every field, the full fingerprint and the vault entry |
| Audit log | Detections only (removals, alerts, failed actions), same chips, audit chain status, export CSV. The row panel has the full detail and fingerprint |
| Vault | Removed originals, metadata only. **Unlock** shows the original once, for 60 seconds, after you give a reason (10 characters or more) and links to the access log row it wrote. **Restore** sends it to its author by DM from the bot (Slack only) |
| Access log | Failed logins, lockouts, vault unlocks and restores (actor, reason, time), automatic purges. Its own chain status and CSV export. Successful logins are not recorded |
| Connectors | One row per connector: connected or not, workspace or bot, mode, last finding. Open a row for what it can and cannot do, users, chats and permissions (missing scopes in red) |
| Settings | `ossdlp.yaml` as the connector sees it: channel mode, DMs, admin channel, overrides, vault expiry, restore. Read-only in this version |

Every time on screen and in the chart is India Standard Time. On a phone the sidebar becomes a
bottom bar (Overview, Findings, Audit log, Vault, More) and tables become stacked rows.

Set `OSSDLP_HELP_URL` (for example a `https://wa.me/...` link) to show "Help on WhatsApp" in the
sidebar. It is hidden when unset.

## Names instead of Slack ids

People, channels and DMs are shown by name: "Asha Rao", "#eng", "Your DM (notes to self)",
"DM with Asha Rao", "Group DM: Asha Rao, Ravi K". Hover a name to see the Slack id.

- Names are looked up with `users.info` and `conversations.info` and cached in the `names`
  table for 24 hours. The audit and access logs keep the ids (stable, part of the hash
  chain); names are display only.
- DMs and group DMs are looked up with the admin's user token, because the bot is not a
  member of them.
- Needs the scopes `users:read`, `channels:read`, `groups:read` (bot) and `im:read`,
  `mpim:read` (admin user). Until the app is reinstalled with them, the dashboard shows ids,
  and a failed lookup is retried after 5 minutes (failures are never stored).
- Search matches names that have been looked up at least once.

## Two logs

| Log | Table | What is in it |
|---|---|---|
| Audit log | `audit` | Detections: removals, alerts, failed actions. Masked value and keyed fingerprint, never the raw value |
| Access log | `access_log` | Who touched originals or failed to get in: failed logins, lockouts, vault unlocks (allowed or refused), restores, purges. Actor, reason, time |

Each has its own hash chain and its own verify (`ossdlp audit verify`, `ossdlp access verify`,
and the status shown on each page). Older versions wrote admin logins, unlocks, restores and
purges into `audit`; those rows stay there (removing them would break the chain) and are
filtered out of every view and export.

## Security

- **Bound to localhost** by default. Requests with any other `Host` header are refused
  (this also blocks DNS-rebinding tricks). To reach it from elsewhere, put it behind an HTTPS
  reverse proxy and add the host name to `OSSDLP_ALLOWED_HOSTS`.
- **One admin, one password.** Wrong passwords are written to the access log. After 5 wrong
  tries from one address in 15 minutes, login is refused for 15 minutes and a lockout row is
  written. Successful logins are not recorded.
- **Session cookie:** random id, httpOnly, `SameSite=Strict`, `Secure` when served over
  HTTPS, 12 hours. Sessions live in memory, so restarting `serve` signs everyone out.
- **CSRF:** every write needs the session's token in an `X-CSRF-Token` header (the UI reads
  it from the `ossdlp_csrf` cookie).
- **Vault:** lists never include ciphertext or plaintext. The original is returned only by
  `POST /api/vault/{id}/unlock`, with `Cache-Control: no-store`, and only after a reason is
  given. Every unlock and restore is in the access log as `dashboard-admin` with the reason.
- **Headers:** `Content-Security-Policy` (self only), `X-Frame-Options: DENY`,
  `Referrer-Policy: no-referrer`, `Cache-Control: no-store` on the API.
- **No telemetry.** The UI kit's telemetry ping is switched off and fonts are bundled, so the
  dashboard makes no requests outside your server.

## API

All routes are under `/api` and need a session, except `POST /api/auth/login`,
`GET /api/health` (`{ok, version, demo}`, for health checks) and `/healthz`. Lists follow react-admin's simple REST style:

```
GET /api/findings?sort=["id","DESC"]&range=[0,24]&filter={"entity_type":"pan"}
-> Content-Range: findings 0-24/319   X-Total-Count: 319
```

| Method and path | What it does |
|---|---|
| `POST /api/auth/login` `{password}` | Start a session |
| `POST /api/auth/logout` | End it |
| `GET /api/auth/me` | Who is signed in, plus `demo`, `version` and `help_url` |
| `GET /api/findings`, `GET /api/findings/{id}` | Removals and alerts, with `user_name`, `channel_name`, `workspace_name`. Filters: `entity_type`, `channel`, `user`, `action`, `result`, `date_gte`, `date_lte`, `q` (also matches names) |
| `GET /api/audit`, `GET /api/audit/{id}` | Detection rows, same filters |
| `GET /api/findings/facets?filter=...`, `GET /api/audit/facets?filter=...` | `{entity_type: {pan: 2, ...}, tool: {slack: 4, ...}}`. Each facet honours every other filter but not its own |
| `GET /api/audit/verify` | `{ok, rows, first_bad_id}` for the whole audit chain |
| `GET /api/audit/export.csv?filter=...` | Streamed CSV of detections, same filters |
| `GET /api/access`, `GET /api/access/{id}` | Access log. Filters: `action`, `result`, `actor`, `target`, `date_gte`, `date_lte`, `q` |
| `GET /api/access/verify` | `{ok, rows, first_bad_id}` for the access chain |
| `GET /api/access/export.csv?filter=...` | CSV of the access log |
| `GET /api/vault`, `GET /api/vault/{id}` | Metadata: id, created, expires, channel, user, entity types |
| `POST /api/vault/{id}/unlock` `{reason}` | The original text, once, and the `access_id` of the access log row. Reason 10 to 500 characters |
| `POST /api/vault/{id}/restore` `{reason}` | DM the original to its author; returns `access_id`. Same reason rule |
| `GET /api/connectors`, `GET /api/connectors/slack` | Connection status, ids, scopes, events, capabilities, `mode` (from `ossdlp.yaml`), `last_event_at` and `findings_count` |
| `GET /api/config` | Current `ossdlp.yaml`, read-only |
| `GET /api/stats?days=14` | Overview numbers for the last `days` (1 to 90) IST days: `totals` (findings = removed + alerted + failed, plus vault entries), `previous` (same numbers for the period before), `by_tool`, `by_day` (removed, alerted, failed, slack, telegram), `by_entity_type`, `latest`, `chain` |

## Not in this version

- Editing settings from the dashboard (edit `ossdlp.yaml` and restart the connector).
- More than one admin, roles, SSO.
- Dismiss or mark a finding as a false positive.
