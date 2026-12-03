#!/bin/sh
# First run: write .env (with fresh keys and an admin password) and ossdlp.yaml from the
# examples. Never overwrites a file that already exists. Needs only sh and openssl.
#
#   ./scripts/init.sh
set -eu

cd "$(dirname "$0")/.."

b64url() { openssl rand -base64 "$1" | tr '+/' '-_' | tr -d '\n'; }

if [ -e .env ]; then
  echo ".env already exists, left as is (delete it first to start over)."
else
  command -v openssl >/dev/null 2>&1 || { echo "error: openssl is needed to generate keys" >&2; exit 1; }
  vault_key=$(b64url 32)
  hmac_key=$(b64url 32)
  password=$(b64url 18)
  # .env holds the keys: owner-only. (umask in a subshell so it does not leak to
  # ossdlp.yaml, which the container user, uid 10001, must be able to read.)
  ( umask 077; awk -v v="$vault_key" -v h="$hmac_key" -v p="$password" '
    /^OSSDLP_VAULT_KEY=$/      { print "OSSDLP_VAULT_KEY=" v; next }
    /^OSSDLP_HMAC_KEY=$/       { print "OSSDLP_HMAC_KEY=" h; next }
    /^OSSDLP_ADMIN_PASSWORD=$/ { print "OSSDLP_ADMIN_PASSWORD=" p; next }
    { print }
  ' .env.example > .env.tmp )
  mv .env.tmp .env
  chmod 600 .env
  echo "wrote .env with a new vault key, HMAC key and admin password."
  echo
  echo "  Admin password: $password"
  echo
  echo "Back up OSSDLP_VAULT_KEY from .env somewhere safe (a password manager)."
  echo "Without it, removed originals in the vault cannot be read."
fi

if [ -e ossdlp.yaml ]; then
  echo "ossdlp.yaml already exists, left as is."
else
  cp ossdlp.example.yaml ossdlp.yaml
  chmod 644 ossdlp.yaml
  echo "wrote ossdlp.yaml from ossdlp.example.yaml (set admin_channel and modes)."
fi

echo
echo "Next: put your Slack and/or Telegram tokens in .env, then"
echo "  docker compose --profile slack --profile telegram up -d"
