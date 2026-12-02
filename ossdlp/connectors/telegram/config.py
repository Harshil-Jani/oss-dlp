"""The ``telegram:`` section of ossdlp.yaml.

    telegram:
      mode: auto            # auto | alert | off, for every group the bot is in
      admin_chat: null      # chat id for alerts and removal notices, or null
      chats:                # per-chat overrides, keyed by chat id
        "-1001234567890": alert

``vault_expiry_days`` at the top level applies to Telegram too.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from ossdlp.connectors.slack.config import (
    CONFIG_PATH_ENV,
    DEFAULT_CONFIG_PATH,
    ConfigError,
    Mode,
    _mode,
)


@dataclass
class TelegramConfig:
    mode: Mode = Mode.AUTO
    admin_chat: str | None = None
    chats: dict[str, Mode] = field(default_factory=dict)
    vault_expiry_days: int = 7

    def mode_for(self, chat_id: str) -> Mode:
        return self.chats.get(str(chat_id), self.mode)

    @classmethod
    def from_dict(cls, data: dict | None) -> TelegramConfig:
        data = data or {}
        if not isinstance(data, dict):
            raise ConfigError("config must be a mapping")
        tg = data.get("telegram") or {}
        if not isinstance(tg, dict):
            raise ConfigError("telegram must be a mapping")
        unknown = set(tg) - {"mode", "admin_chat", "chats"}
        if unknown:
            raise ConfigError(f"unknown telegram config keys: {', '.join(sorted(unknown))}")
        chats = tg.get("chats") or {}
        if not isinstance(chats, dict):
            raise ConfigError("telegram.chats must be a mapping of chat id to mode")
        expiry = data.get("vault_expiry_days", 7)
        if not isinstance(expiry, int) or isinstance(expiry, bool) or expiry < 1:
            raise ConfigError("vault_expiry_days must be a whole number of at least 1")
        admin = tg.get("admin_chat")
        return cls(
            mode=_mode(tg.get("mode", "auto"), "telegram.mode"),
            admin_chat=str(admin) if admin not in (None, "") else None,
            chats={str(k): _mode(v, f"telegram.chats.{k}") for k, v in chats.items()},
            vault_expiry_days=expiry,
        )

    @classmethod
    def load(cls, path: str | None = None) -> TelegramConfig:
        p = Path(path or os.environ.get(CONFIG_PATH_ENV, DEFAULT_CONFIG_PATH))
        if p.is_dir():
            raise ConfigError(f"{p} is a directory; copy ossdlp.example.yaml to ossdlp.yaml")
        if not p.exists():
            if path:
                raise ConfigError(f"config file not found: {p}")
            return cls()
        return cls.from_dict(yaml.safe_load(p.read_text()))
