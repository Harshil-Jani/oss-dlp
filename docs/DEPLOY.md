# Install OSS-DLP on a server

About 15 minutes on a fresh Ubuntu server. Everything runs from one Docker image,
`ghcr.io/harshil-jani/oss-dlp`, with Docker Compose.

> **The image is not published yet.** Until it is, Docker Compose builds it from your copy of
> the code the first time you start it (a few minutes). Commands below that pull the image
> say so.

| Part | Compose service | Turn it on with |
|---|---|---|
| Admin dashboard | `admin` | starts with any of `slack`, `telegram`, `proxy`, or `--profile admin` alone |
| Slack connector | `slack` | `--profile slack` |
| Telegram connector | `telegram` | `--profile telegram` |
| HTTPS in front of the admin (Caddy) | `proxy` | `--profile proxy` |
| Demo with fake data | `demo` | `--profile demo` |

## Try it first (no tokens)

```bash
docker run --rm -p 127.0.0.1:8788:8788 ghcr.io/harshil-jani/oss-dlp demo
```

Open http://127.0.0.1:8788. Everything you see is fake. Ctrl+C stops it and deletes the data.

This needs the published image. Until then, run `docker compose --profile demo up` from a clone
of the repo instead.

## What you need

| | Minimum | Notes |
|---|---|---|
| Server | 1 vCPU, 1 GB RAM, 10 GB disk | Ubuntu 22.04 or 24.04, amd64 or arm64 |
| Memory used | admin about 40 MB idle (measured) | slack and telegram are separate containers; plan about 100 MB each, not yet measured with live traffic |
| Disk | about 280 MB for the image | the database grows with findings; the vault purges originals after `vault_expiry_days` |
| Network out | `slack.com`, `api.telegram.org` | connectors make outbound connections only |
| Network in | none | only 80 and 443 if you use the `proxy` profile |
| Docker | Engine 24+, Compose v2.24+ | |

## 1. Install Docker

```bash
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker "$USER"   # then log out and back in
docker compose version            # needs v2.24 or newer
```

## 2. Get the files and generate keys

```bash
git clone https://github.com/Harshil-Jani/oss-dlp.git
cd oss-dlp
./scripts/init.sh
```

`init.sh` writes `.env` with a fresh vault key, HMAC key and admin password (it prints the
password once), and copies `ossdlp.example.yaml` to `ossdlp.yaml`. It never overwrites a file
that already exists.

**Back up `OSSDLP_VAULT_KEY` now**, in a password manager. Without it, removed originals in the
vault cannot be read, and no one can recover them.

No git on the server? Once the image is published, `ossdlp keygen` prints the same three values:
`docker run --rm ghcr.io/harshil-jani/oss-dlp keygen`.

## 3. Add your tokens and settings

Edit `.env`:

- Slack: `SLACK_BOT_TOKEN`, `SLACK_APP_TOKEN`, `SLACK_ADMIN_USER_TOKEN`
  ([how to get them](connectors/slack.md)).
- Telegram: `TELEGRAM_BOT_TOKEN` ([how](connectors/telegram.md)).
- Pin a version for production: `OSSDLP_VERSION=0.1.0` (default `latest`).

Edit `ossdlp.yaml`: `admin_channel`, channel modes, `telegram.admin_chat`.

## 4. Start

Turn on only the connectors you use:

```bash
docker compose pull
docker compose --profile slack --profile telegram up -d
docker compose ps        # every service should say (healthy) within a minute
docker compose logs -f slack telegram
```

Until the image is published, `docker compose pull` stops with `denied`. Skip it: `up -d`
builds the image instead.

The Slack log shows `starting Socket Mode`; Telegram shows `telegram bot @yourbot`. A wrong
or missing token prints one line, for example
`error: Slack rejected SLACK_BOT_TOKEN: invalid_auth (the token is wrong or was revoked)`,
and the container retries with a growing delay. Fix `.env` and run the `up -d` again.

The dashboard is now on the server's loopback: http://127.0.0.1:8787. From your laptop:
`ssh -L 8787:127.0.0.1:8787 you@server`, then open http://127.0.0.1:8787.

## 5. HTTPS for the dashboard (optional)

The dashboard holds the vault. Do not publish port 8787 to the internet. Put HTTPS in front.

### Option A: the built-in Caddy profile

Point a DNS name (for example `dlp.example.com`) at the server, open ports 80 and 443, then add
to `.env`:

```bash
OSSDLP_DOMAIN=dlp.example.com
OSSDLP_ALLOWED_HOSTS=dlp.example.com
FORWARDED_ALLOW_IPS=*
```

```bash
sudo ufw allow 80,443/tcp && sudo ufw allow 443/udp   # if ufw is on
docker compose --profile slack --profile telegram --profile proxy up -d
```

Caddy gets and renews the certificate on its own. Open https://dlp.example.com.

### Option B: your own Caddy (or nginx) on the host

```
dlp.example.com {
	reverse_proxy 127.0.0.1:8787
}
```

Set `OSSDLP_ALLOWED_HOSTS` and `FORWARDED_ALLOW_IPS=*` in `.env` the same way, and
`docker compose --profile slack --profile telegram up -d` again.

Why the three settings:

| Setting | What it does |
|---|---|
| `OSSDLP_ALLOWED_HOSTS` | The dashboard refuses any other `Host` header (blocks DNS rebinding) |
| `FORWARDED_ALLOW_IPS=*` | Trust the proxy's `X-Forwarded-*` headers, so the login cookie is `Secure` and the 5-tries lockout sees the real client address. Safe only while the admin port stays bound to `127.0.0.1` (the default) |
| `OSSDLP_DOMAIN` | The name Caddy gets a certificate for (Option A only) |

## 6. Backups

Back up two things, and keep them apart:

1. **The database** (vault, audit log, access log), in the `oss-dlp_ossdlp-data` volume.
2. **`.env`** (the vault key and HMAC key), plus `ossdlp.yaml`.

The vault is encrypted with the key in `.env`, so a database backup alone does not expose
removed originals. Store the two in different places.

Take a consistent copy while everything runs:

```bash
mkdir -p ~/ossdlp-backups
docker compose exec -T admin ossdlp backup - > ~/ossdlp-backups/ossdlp-$(date +%F).db
```

Daily at 02:30, keeping 30 days (`crontab -e`):

```
30 2 * * * cd $HOME/oss-dlp && docker compose exec -T admin ossdlp backup - > $HOME/ossdlp-backups/ossdlp-$(date +\%F).db && find $HOME/ossdlp-backups -name 'ossdlp-*.db' -mtime +30 -delete
```

Copy `~/ossdlp-backups` off the server (object storage, another machine).

Restore:

```bash
docker compose --profile slack --profile telegram stop
docker compose run --rm -T --no-deps --entrypoint sh admin \
  -c 'rm -f /data/ossdlp.db-wal /data/ossdlp.db-shm && cat > /data/ossdlp.db' < ~/ossdlp-backups/ossdlp-2026-12-01.db
docker compose --profile slack --profile telegram up -d
docker compose exec admin ossdlp audit verify
```

Use the same `.env` (same vault and HMAC keys) as when the backup was taken.

## 7. Upgrades and rollback

```bash
docker compose exec -T admin ossdlp backup - > ~/ossdlp-backups/pre-upgrade.db
# set OSSDLP_VERSION=<new version> in .env (or leave latest)
docker compose pull
docker compose --profile slack --profile telegram up -d
docker compose ps
```

Roll back: set `OSSDLP_VERSION` to the previous version and run the same `pull` and `up -d`.
Schema changes are additive, so an older version still reads the database. If a release
notes otherwise, restore the pre-upgrade backup.

Updating the compose file itself: `git pull` in the `oss-dlp` folder.

## 8. Monitoring

| What | How |
|---|---|
| Container health | `docker compose ps`. Admin: `GET /api/health`. Connectors: a heartbeat file refreshed every 30 s while Slack is connected, after every Telegram poll |
| Uptime monitor | `https://dlp.example.com/api/health` returns `{"ok": true, "version": "..."}`, no login needed |
| Logs | `docker compose logs -f`. Rotated at 10 MB, 5 files per service |
| Audit integrity | `docker compose exec admin ossdlp audit verify` and `ossdlp access verify` |

Docker does not restart a container that is only unhealthy. To get told, point an uptime
monitor at `/api/health` and alert on `docker compose ps` showing `unhealthy` (or run
[autoheal](https://github.com/willfarrell/docker-autoheal)).

## Day to day

Put `docker compose exec admin` in front of any CLI command:

```bash
docker compose exec admin ossdlp audit export > audit.csv
docker compose exec admin ossdlp vault unlock <id> --actor you@example.com --reason "ticket 123"
docker compose exec slack ossdlp slack-restore <id> --actor you@example.com --reason "false alarm"
```

## Security defaults

- The admin is published on `127.0.0.1` only. `OSSDLP_ADMIN_BIND` and `OSSDLP_ADMIN_PORT`
  change that; keep it behind HTTPS.
- Containers run as uid 10001, with a read-only root filesystem, all capabilities dropped and
  `no-new-privileges`. Only `/data` (volume) and `/tmp` (memory) are writable.
- Several containers write one SQLite file in WAL mode with a busy timeout. Keep the volume
  on local disk; SQLite locking is not safe on NFS or other network file systems.
- If you use a bind mount instead of the named volume, `sudo chown 10001:10001` the folder.

## Troubleshooting

| You see | Fix |
|---|---|
| `bind source path does not exist: .../ossdlp.yaml` | Run `./scripts/init.sh` or `cp ossdlp.example.yaml ossdlp.yaml` |
| `error: OSSDLP_VAULT_KEY is not set` | Run `./scripts/init.sh` on a fresh folder, or add the keys from `ossdlp keygen` |
| `error: missing environment variables: SLACK_...` | Fill the Slack tokens in `.env`, then `up -d` |
| `error: Slack rejected SLACK_APP_TOKEN: invalid_auth` | Make a new app-level token with `connections:write` |
| `error: Telegram rejected TELEGRAM_BOT_TOKEN: 401 Unauthorized` | Copy the token again from @BotFather |
| `409 Conflict` in the Telegram log | Another copy of the bot is polling (or a webhook is set). Run one copy only |
| `400 Invalid host header` in the browser | Add your host name to `OSSDLP_ALLOWED_HOSTS` |
| Login lockout hits everyone at once | Set `FORWARDED_ALLOW_IPS=*` (behind a proxy) |
