"""Telegram connector: delete + masked notice in groups where the bot is an admin."""

from .client import BotApi, HttpBotApi, TelegramError
from .config import TelegramConfig
from .guard import TelegramGuard, TgResult

__all__ = ["BotApi", "HttpBotApi", "TelegramConfig", "TelegramError", "TelegramGuard", "TgResult"]
