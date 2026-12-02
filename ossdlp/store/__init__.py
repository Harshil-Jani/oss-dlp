"""Store: encrypted vault for removed originals plus the audit log. SQLite by default."""

from __future__ import annotations

from dataclasses import dataclass

from .access import AccessLog
from .audit import AuditLog, ChainStatus
from .db import default_db_path
from .events import EventLedger
from .keys import load_hmac_key, load_vault_key
from .vault import DEFAULT_EXPIRY_DAYS, Vault, VaultEntry, VaultError

__all__ = [
    "AccessLog",
    "AuditLog",
    "ChainStatus",
    "EventLedger",
    "Store",
    "Vault",
    "VaultEntry",
    "VaultError",
]


@dataclass
class Store:
    audit: AuditLog
    vault: Vault
    events: EventLedger
    access: AccessLog

    @classmethod
    def open(
        cls,
        db_path: str | None = None,
        *,
        vault_key: bytes | None = None,
        hmac_key: bytes | None = None,
        expiry_days: int = DEFAULT_EXPIRY_DAYS,
    ) -> Store:
        """Open the store. Keys come from OSSDLP_VAULT_KEY / OSSDLP_HMAC_KEY (required)."""
        path = db_path or default_db_path()
        audit = AuditLog(path, hmac_key if hmac_key is not None else load_hmac_key())
        access = AccessLog(path)
        vault = Vault(
            path,
            vault_key if vault_key is not None else load_vault_key(),
            access,
            expiry_days=expiry_days,
        )
        return cls(audit=audit, vault=vault, events=EventLedger(path), access=access)
