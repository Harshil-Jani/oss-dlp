"""Key loading. Maskline refuses to start without its keys; it never makes one up."""

from __future__ import annotations

import base64
import binascii
import os
import secrets

VAULT_KEY_ENV = "MASKLINE_VAULT_KEY"
HMAC_KEY_ENV = "MASKLINE_HMAC_KEY"
MIN_HMAC_KEY_BYTES = 32


class KeyConfigError(RuntimeError):
    """A required key is missing or malformed."""


def _decode(name: str, value: str) -> bytes:
    try:
        return base64.urlsafe_b64decode(value.encode() + b"=" * (-len(value) % 4))
    except (binascii.Error, ValueError) as e:
        raise KeyConfigError(f"{name} is not valid url-safe base64") from e


def load_vault_key(value: str | None = None) -> bytes:
    """32-byte AES-256-GCM key, url-safe base64 encoded, from MASKLINE_VAULT_KEY."""
    raw = value if value is not None else os.environ.get(VAULT_KEY_ENV)
    if not raw:
        raise KeyConfigError(f"{VAULT_KEY_ENV} is not set. Generate one with: maskline keygen")
    key = _decode(VAULT_KEY_ENV, raw.strip())
    if len(key) != 32:
        raise KeyConfigError(f"{VAULT_KEY_ENV} must decode to 32 bytes, got {len(key)}")
    return key


def load_hmac_key(value: str | None = None) -> bytes:
    """Per-install secret for fingerprints, url-safe base64 encoded, from MASKLINE_HMAC_KEY."""
    raw = value if value is not None else os.environ.get(HMAC_KEY_ENV)
    if not raw:
        raise KeyConfigError(f"{HMAC_KEY_ENV} is not set. Generate one with: maskline keygen")
    key = _decode(HMAC_KEY_ENV, raw.strip())
    if len(key) < MIN_HMAC_KEY_BYTES:
        raise KeyConfigError(f"{HMAC_KEY_ENV} must decode to at least {MIN_HMAC_KEY_BYTES} bytes")
    return key


def generate_key() -> str:
    """A fresh random 32-byte key, url-safe base64 encoded."""
    return base64.urlsafe_b64encode(secrets.token_bytes(32)).decode()
