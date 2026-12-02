"""ossdlp.yaml loading.

Example::

    mode: auto              # auto | alert | off, applies to every channel the bot is in
    admin_channel: C0ADMIN1 # channel id for alerts; invite the bot to it
    vault_expiry_days: 7
    restore: notify_author  # the only restore mode in v0: original goes to its author by DM
    dms: auto               # DMs and group DMs of the installing admin (see below)
    channels:               # per-channel overrides, keyed by channel id
      C0SUPPORT: alert
      C0RANDOM: "off"       # quote it: bare off is a YAML boolean
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path

import yaml

CONFIG_PATH_ENV = "OSSDLP_CONFIG"
DEFAULT_CONFIG_PATH = "ossdlp.yaml"


class Mode(StrEnum):
    AUTO = "auto"  # high confidence: delete + masked repost; low confidence: admin alert
    ALERT = "alert"  # every finding: admin alert only
    OFF = "off"  # ignore the channel


RESTORE_MODES = ("notify_author",)


# dms (DMs and group DMs the installing admin is in, received through the admin's user
# token): auto = the admin's own messages are removed like in an auto channel and messages
# from other people only alert; alert = every finding only alerts; off = DMs are ignored.


class ConfigError(ValueError):
    pass


def _mode(value: object, where: str) -> Mode:
    # YAML 1.1 turns bare on/off/yes/no into booleans; accept them rather than surprise.
    if value is False:
        return Mode.OFF
    if value is True:
        return Mode.AUTO
    try:
        return Mode(str(value).strip().lower())
    except ValueError as e:
        raise ConfigError(f"{where}: mode must be auto, alert or off, got {value!r}") from e


@dataclass
class SlackConfig:
    mode: Mode = Mode.AUTO
    admin_channel: str | None = None
    vault_expiry_days: int = 7
    channels: dict[str, Mode] = field(default_factory=dict)
    restore: str = "notify_author"
    dms: Mode = Mode.AUTO

    def mode_for(self, channel: str) -> Mode:
        return self.channels.get(channel, self.mode)

    @classmethod
    def from_dict(cls, data: dict[str, object] | None) -> SlackConfig:
        data = data or {}
        if not isinstance(data, dict):
            raise ConfigError("config must be a mapping")
        # "telegram" belongs to the Telegram connector (ossdlp/connectors/telegram/config.py).
        known = {
            "mode", "admin_channel", "vault_expiry_days", "channels", "restore", "dms", "telegram",
        }  # fmt: skip
        unknown = set(data) - known
        if unknown:
            raise ConfigError(f"unknown config keys: {', '.join(sorted(unknown))}")
        channels_raw = data.get("channels") or {}
        if not isinstance(channels_raw, dict):
            raise ConfigError("channels must be a mapping of channel id to mode")
        expiry = data.get("vault_expiry_days", 7)
        if not isinstance(expiry, int) or isinstance(expiry, bool) or expiry < 1:
            raise ConfigError("vault_expiry_days must be a whole number of at least 1")
        admin = data.get("admin_channel")
        restore = str(data.get("restore", "notify_author"))
        if restore not in RESTORE_MODES:
            raise ConfigError(
                f"restore must be one of {', '.join(RESTORE_MODES)} for now, got {restore!r}"
            )
        return cls(
            mode=_mode(data.get("mode", "auto"), "mode"),
            admin_channel=str(admin) if admin else None,
            vault_expiry_days=expiry,
            channels={str(k): _mode(v, f"channels.{k}") for k, v in channels_raw.items()},
            restore=restore,
            dms=_mode(data.get("dms", "auto"), "dms"),
        )

    @classmethod
    def load(cls, path: str | None = None) -> SlackConfig:
        p = Path(path or os.environ.get(CONFIG_PATH_ENV, DEFAULT_CONFIG_PATH))
        if p.is_dir():
            raise ConfigError(f"{p} is a directory; copy ossdlp.example.yaml to ossdlp.yaml")
        if not p.exists():
            if path:
                raise ConfigError(f"config file not found: {p}")
            return cls()
        return cls.from_dict(yaml.safe_load(p.read_text()))
