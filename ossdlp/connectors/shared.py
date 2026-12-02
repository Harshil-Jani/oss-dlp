"""Pieces every connector shares: the marker, entity labels, rotate-this-key guidance and
the "an AWS key `AKIA****WXYZ`" description. Moved out of the Slack connector when the
second connector (Telegram) arrived; the wording is unchanged.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

from ossdlp.scanner import Finding

# Prefix of every message the guard posts with the admin's user token. Messages from the
# admin that start with it are never scanned, so the guard cannot react to itself.
MARKER = "[OSS-DLP]"

LABELS = {
    "aws_access_key_id": "an AWS key",
    "aws_secret_access_key": "an AWS secret key",
    "github_token": "a GitHub token",
    "stripe_key": "a Stripe key",
    "slack_token": "a Slack token",
    "private_key": "a private key",
    "db_connection_url": "a database password",
    "jwt": "a JWT",
    "aadhaar": "an Aadhaar number",
    "pan": "a PAN",
    "card_number": "a card number",
}

GUIDANCE = {
    "aws_access_key_id": "Deactivate this AWS access key in IAM and create a new one, then "
    "check CloudTrail for activity you do not recognise.",
    "aws_secret_access_key": "Deactivate the AWS access key this secret belongs to and create a "
    "new one, then check CloudTrail for activity you do not recognise.",
    "github_token": "Revoke this token in GitHub (Settings > Developer settings > Personal "
    "access tokens, or the OAuth app that issued it) and create a new one.",
    "stripe_key": "Roll this key in the Stripe Dashboard (Developers > API keys) and update "
    "the services that use it.",
    "slack_token": "Revoke this token from the Slack app's settings page and reinstall the app "
    "to get a new one.",
    "private_key": "Treat this key pair as compromised: generate a new one, replace it wherever "
    "it is installed, and revoke the old key or certificate.",
    "db_connection_url": "Change this database user's password and update the services that "
    "connect with it.",
    "jwt": "If this token is still valid, revoke the session or rotate the signing key behind it.",
    "aadhaar": "Aadhaar numbers should not be shared in Slack. If someone needs it, use the "
    "approved channel for personal data.",
    "pan": "PAN numbers should not be shared in Slack. If someone needs it, use the approved "
    "channel for personal data.",
    "card_number": "Card numbers should not be shared in Slack. If this is a real card, the "
    "cardholder should ask their bank to block it.",
}


def label(entity_type: str) -> str:
    return LABELS.get(entity_type, "sensitive data")


def _join(parts: Sequence[str]) -> str:
    if len(parts) <= 1:
        return "".join(parts)
    return ", ".join(parts[:-1]) + " and " + parts[-1]


def describe(findings: Sequence[Finding], code: Callable[[str], str] = lambda s: f"`{s}`") -> str:
    """'an AWS key `AKIA****WXYZ` and a PAN `XXXXXX234F`'"""
    return _join([f"{label(f.entity_type)} {code(f.masked_short)}" for f in findings])
