"""Encrypted vault for removed originals.

Originals are encrypted with AES-256-GCM (key from OSSDLP_VAULT_KEY), bound to their row
id as associated data, and expire after ``expiry_days`` (7 by default). Reading one back
needs an actor and a reason, and every attempt, allowed or not, writes an access log row.
"""

from __future__ import annotations

import os
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .access import AccessLog
from .audit import utcnow
from .db import connect, init_db

DEFAULT_EXPIRY_DAYS = 7
NONCE_BYTES = 12


class VaultError(RuntimeError):
    pass


@dataclass(frozen=True)
class VaultEntry:
    id: str
    created_at: str
    expires_at: str
    tool: str
    workspace: str | None
    channel: str | None
    message_ts: str | None
    user: str | None
    text: str


class Vault:
    def __init__(
        self,
        db_path: str,
        key: bytes,
        access: AccessLog,
        expiry_days: int = DEFAULT_EXPIRY_DAYS,
    ):
        if expiry_days < 1:
            raise ValueError("expiry_days must be at least 1")
        self.db_path = db_path
        self._aead = AESGCM(key)
        self.access = access
        self.expiry_days = expiry_days
        init_db(db_path)

    def _encrypt(self, entry_id: str, text: str) -> bytes:
        nonce = os.urandom(NONCE_BYTES)
        return nonce + self._aead.encrypt(nonce, text.encode(), entry_id.encode())

    def _decrypt(self, entry_id: str, blob: bytes) -> str:
        try:
            plain = self._aead.decrypt(blob[:NONCE_BYTES], blob[NONCE_BYTES:], entry_id.encode())
        except InvalidTag as e:
            raise VaultError("vault entry could not be decrypted (wrong key or tampered)") from e
        return plain.decode()

    def put(
        self,
        text: str,
        *,
        tool: str,
        workspace: str | None = None,
        channel: str | None = None,
        message_ts: str | None = None,
        user: str | None = None,
        now: datetime | None = None,
    ) -> str:
        """Encrypt and store ``text``. Returns the vault id."""
        entry_id = uuid.uuid4().hex
        created = now or utcnow()
        expires = created + timedelta(days=self.expiry_days)
        with connect(self.db_path) as conn:
            conn.execute(
                "INSERT INTO vault (id, created_at, expires_at, tool, workspace, channel,"
                " message_ts, user, ciphertext) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    entry_id,
                    created.isoformat(),
                    expires.isoformat(),
                    tool,
                    workspace,
                    channel,
                    message_ts,
                    user,
                    self._encrypt(entry_id, text),
                ),
            )
        return entry_id

    def discard(self, entry_id: str) -> None:
        """Drop an entry straight away (used when the removal it backed up did not happen)."""
        with connect(self.db_path) as conn:
            conn.execute("DELETE FROM vault WHERE id = ?", (entry_id,))

    def unlock(self, entry_id: str, actor: str, reason: str, *, tool: str = "cli") -> VaultEntry:
        """Decrypt one entry. Needs an actor and a reason; always writes an access log row."""
        actor, reason = (actor or "").strip(), (reason or "").strip()

        def deny(result: str) -> VaultError:
            self.access.record(
                tool=tool,
                action="vault_unlock",
                result=result,
                actor=actor or None,
                target=f"vault:{entry_id}",
                reason=reason or None,
            )
            return VaultError(f"unlock {result}")

        if not actor or not reason:
            raise deny("denied_missing_actor_or_reason")
        with connect(self.db_path) as conn:
            row = conn.execute("SELECT * FROM vault WHERE id = ?", (entry_id,)).fetchone()
        if row is None:
            raise deny("not_found")
        if datetime.fromisoformat(row["expires_at"]) <= utcnow():
            raise deny("expired")
        text = self._decrypt(entry_id, row["ciphertext"])
        self.access.record(
            tool=tool,
            action="vault_unlock",
            result="ok",
            actor=actor,
            target=f"vault:{entry_id}",
            reason=reason,
            detail=f"channel:{row['channel']} author:{row['user']}",
        )
        return VaultEntry(
            id=row["id"],
            created_at=row["created_at"],
            expires_at=row["expires_at"],
            tool=row["tool"],
            workspace=row["workspace"],
            channel=row["channel"],
            message_ts=row["message_ts"],
            user=row["user"],
            text=text,
        )

    def purge_expired(self, *, now: datetime | None = None) -> int:
        """Delete every expired entry. Returns how many were removed; logs the count."""
        cutoff = (now or utcnow()).isoformat()
        with connect(self.db_path) as conn:
            cur = conn.execute("DELETE FROM vault WHERE expires_at <= ?", (cutoff,))
            count = cur.rowcount
        if count:
            self.access.record(
                tool="ossdlp",
                action="vault_purge",
                result="ok",
                actor="system",
                detail=f"purged:{count}",
            )
        return count

    def count(self) -> int:
        with connect(self.db_path) as conn:
            return int(conn.execute("SELECT COUNT(*) FROM vault").fetchone()[0])
