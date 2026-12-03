# Demo

Show OSS-DLP to anyone in seconds. No Slack or Telegram tokens, no keys to generate.

With Docker, from a clone of the repo:

```bash
docker compose --profile demo up
```

Without Docker (needs [uv](https://docs.astral.sh/uv/)):

```bash
uv run ossdlp demo
```

It builds a throwaway store, fills it with fake findings, and serves the admin dashboard at
**http://127.0.0.1:8788** (8788, so it never clashes with a live install on 8787). There is no
password. Press Ctrl+C to stop; the demo data is deleted.

Without Docker, the dashboard UI must be built once (`cd admin && npm ci && npm run build`);
without it the API still runs and `/` says how to build it. The Docker image already has it.

## Options

| Option | What it does |
|---|---|
| `--simulate` | Adds a new fake finding about every 10 seconds, so the dashboard looks alive |
| `--no-open` | Do not open the browser |
| `--data DIR` | Keep the demo store in `DIR` instead of a temp folder (not deleted on exit) |
| `--port N` | Port, default `8788` |
| `--host H` | Must be localhost (`127.0.0.1`, `localhost`, `::1`). Anything else is refused, because the demo has no password |

## What is in it

- About 40 findings over the last 14 days, made by running the real Slack and Telegram
  connectors over invented messages, so every row looks exactly like a live install.
- Slack: `#engineering`, `#support` (alert only), `#payments`, `#devops`, the admin's own DM and
  a DM. Telegram: "Ops India" and "Support L2" (alert only).
- Every entity type: AWS key, GitHub token, Stripe key, Slack token, private key, database
  URL, JWT, PAN, Aadhaar, card number. Removals, alerts, and two failed deletes.
- Vault entries with fake originals, an access log with three unlocks (with reasons) and one
  failed login, and the hourly purge.
- A blue **Demo data** strip on every page (and on the sign-in card), a **Demo data** tag next to
  the logo, and `# DEMO DATA` as the first line of every CSV export.

## Everything is fake

- Keys carry `DEMO` / `FAKE` markers (for example `AKIADEMOFAKEKEY2...`, `ghp_DEMOfake...`).
- Card numbers are the public test numbers (`4111 1111 1111 1111`, `5555 5555 5555 4444`,
  `4242 4242 4242 4242`). Aadhaar numbers start with `9999` and only have a valid checksum.
  PANs start with `FAKP`.
- People are "Asha (demo)", "Ravi (demo)" and so on. The failed login comes from
  `203.0.113.7`, an address reserved for documentation.
- Keys for the store are random and live only in memory, so the demo vault cannot be opened
  after the demo stops.
