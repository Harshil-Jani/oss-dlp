"""Detectors for API keys, tokens, private keys and credentials in URLs.

Several patterns are adapted from the gitleaks default rule set (MIT licence, see NOTICE).
Every match here is a known key format, so all findings are high confidence.
"""

from __future__ import annotations

import re
from collections.abc import Iterator

from .finding import Confidence, Finding
from .masking import SHORT_STARS, mask_token

# Adapted from gitleaks rule "aws-access-token".
_AWS_ACCESS_KEY = re.compile(r"\b((?:A3T[A-Z0-9]|AKIA|ASIA|ABIA|ACCA)[A-Z2-7]{16})\b")

# A 40-character AWS secret access key is only reported when a context word sits just
# before it; on its own it is indistinguishable from any other base64 string.
_AWS_SECRET_KEY = re.compile(
    r"(?i:aws.{0,20}?secret|secret.{0,20}?access.{0,10}?key|aws_secret_access_key)"
    r"[\"'`\s:=]{1,6}([A-Za-z0-9/+]{40})(?![A-Za-z0-9/+=])"
)

# Adapted from gitleaks rules "github-pat", "github-oauth", "github-fine-grained-pat".
_GITHUB = re.compile(r"\b(gh[po]_[0-9A-Za-z]{36}|github_pat_\w{82})(?!\w)")

# Adapted from gitleaks rule "stripe-access-token", live keys only.
_STRIPE = re.compile(r"\b((?:sk|rk)_live_[0-9A-Za-z]{10,99})(?![0-9A-Za-z])")

# Adapted from gitleaks rules "slack-bot-token" / "slack-user-token", widened to the
# documented xoxb/xoxa/xoxp/xoxr/xoxs families.
_SLACK = re.compile(r"\b(xox[baprs]-[0-9]+-[0-9A-Za-z-]{8,})(?![0-9A-Za-z-])")

# Adapted from gitleaks rule "private-key".
_PEM = re.compile(
    r"-----BEGIN[ A-Z0-9_-]{0,100}PRIVATE KEY(?: BLOCK)?-----[\s\S]{16,}?"
    r"-----END[ A-Z0-9_-]{0,100}PRIVATE KEY(?: BLOCK)?-----"
)
_PEM_HEADER = re.compile(r"-----BEGIN[ A-Z0-9_-]{0,100}PRIVATE KEY(?: BLOCK)?-----")

# Adapted from gitleaks rule "jwt".
_JWT = re.compile(
    r"\b(ey[A-Za-z0-9]{17,}\.ey[A-Za-z0-9/\\_-]{17,}\.(?:[A-Za-z0-9/\\_-]{10,}={0,2})?)"
    r"(?=[`'\"\s;>)]|$)"
)

_DB_URL = re.compile(
    r"\b((?:postgres(?:ql)?|mysql|mariadb|mongodb(?:\+srv)?|rediss?|amqps?|mssql|sqlserver)"
    r"://)([^:/\s@]*):([^@\s/]+)@([^\s/?#]+)"
)
_PLACEHOLDER_PASSWORDS = {"password", "pass", "passwd", "pwd", "secret", "changeme", "xxx"}

_SECRET_PREFIXES = ("github_pat_", "ghp_", "gho_", "sk_live_", "rk_live_")


def _token_finding(entity: str, m: re.Match[str], group: int, prefix: str) -> Finding:
    value = m.group(group)
    return Finding(
        entity_type=entity,
        start=m.start(group),
        end=m.end(group),
        confidence=Confidence.HIGH,
        masked=mask_token(value, prefix),
        masked_short=mask_token(value, prefix, max_stars=SHORT_STARS),
        value=value,
    )


def _is_placeholder(password: str) -> bool:
    if password.lower() in _PLACEHOLDER_PASSWORDS:
        return True
    if set(password) <= {"*", "x", "X", "."}:
        return True
    return password[0] in "$<{[%" or password.endswith((">", "}"))


def find_secrets(text: str) -> Iterator[Finding]:
    for m in _AWS_ACCESS_KEY.finditer(text):
        if m.group(1).endswith("EXAMPLE"):  # AWS documentation sample keys
            continue
        yield _token_finding("aws_access_key_id", m, 1, m.group(1)[:4])

    for m in _AWS_SECRET_KEY.finditer(text):
        yield _token_finding("aws_secret_access_key", m, 1, "")

    for m in _GITHUB.finditer(text):
        prefix = next(p for p in _SECRET_PREFIXES if m.group(1).startswith(p))
        yield _token_finding("github_token", m, 1, prefix)

    for m in _STRIPE.finditer(text):
        yield _token_finding("stripe_key", m, 1, m.group(1)[:8])

    for m in _SLACK.finditer(text):
        yield _token_finding("slack_token", m, 1, m.group(1)[:5])

    for m in _PEM.finditer(text):
        header = _PEM_HEADER.match(m.group(0))
        label = (header.group(0) if header else "-----BEGIN PRIVATE KEY-----") + " [redacted]"
        yield Finding(
            entity_type="private_key",
            start=m.start(),
            end=m.end(),
            confidence=Confidence.HIGH,
            masked=label,
            masked_short=label,
            value=m.group(0),
        )

    for m in _JWT.finditer(text):
        yield _token_finding("jwt", m, 1, "eyJ" if m.group(1).startswith("eyJ") else "")

    for m in _DB_URL.finditer(text):
        scheme, user, password, host = m.group(1), m.group(2), m.group(3), m.group(4)
        if _is_placeholder(password):
            continue
        masked = f"{scheme}{user}:****@{host}"
        yield Finding(
            entity_type="db_connection_url",
            start=m.start(),
            end=m.end(),
            confidence=Confidence.HIGH,
            masked=masked,
            masked_short=masked,
            value=password,
        )
