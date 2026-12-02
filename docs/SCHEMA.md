# Database schema

SQLite (WAL), one file, default `data/ossdlp.db` (`OSSDLP_DB_PATH`). Created on first use;
see `ossdlp/store/db.py`.

| Table | Purpose | Notes |
|---|---|---|
| `audit` | Detection log: removals, alerts, failed actions | Append-only (triggers block UPDATE and DELETE). Hash chain: each row stores `prev_hash` and `row_hash`, and `schema_version` is part of the hashed payload. Masked value plus `fingerprint` = HMAC-SHA256 of the raw value with `OSSDLP_HMAC_KEY`; never the raw value. `detail` holds `vault:<id>` for removals |
| `access_log` | Who touched originals or the dashboard: failed logins, lockouts, vault unlocks (allowed or refused), restores, purges | Append-only, its own hash chain and `schema_version`. Columns: `ts, tool, actor, action, result, target` (`vault:<id>`), `reason, detail`. Successful logins are not recorded |
| `vault` | Removed originals | AES-256-GCM with `OSSDLP_VAULT_KEY`, row id as associated data. `expires_at` (7 days by default); expired rows are deleted |
| `events` | Processed Slack events, so a retry or restart never acts twice | Unique on `(tool, workspace, channel, message_ts, content_digest)` and on `(tool, workspace, source_event_id)`. No text. Pruned after 30 days |
| `posted` | Messages the guard posted with the admin token, so their echoes are skipped | Pruned after 30 days |
| `names` | Display names for Slack ids (`id, kind, name, fetched_at`) | Display only, refreshed after 24 hours. Logs keep the ids |

## Why unlocks and restores are not in `audit`

The audit log answers "what was found and what was done about it"; the access log answers
"who looked at or moved an original". A removal row in `audit` already points to its vault
entry (`detail: vault:<id>`), and every access row points to the same entry (`target:
vault:<id>`), so the two can be joined without writing anything back into `audit`.

Databases created by earlier versions may hold `admin_login`, `vault_unlock`, `restore` and
`vault_purge` rows in `audit`. They stay (deleting them would break the chain) and are
filtered out of every dashboard view and export. `ossdlp audit export` on the command line
still writes every row, for full chain verification.
