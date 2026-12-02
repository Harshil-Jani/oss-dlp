"""The Telegram guard: decides what to do with one update and does it.

Groups and supergroups the bot is in. The bot should be an admin with the "Delete
messages" right: admins receive every message even with privacy mode on, and only then
can it delete other people's messages.

For a high-confidence find in an ``auto`` chat: vault the original, deleteMessage, post a
masked notice in the same chat (same forum topic), DM the author the rotate steps if they
have started a chat with the bot (Telegram refuses otherwise; that is logged and skipped),
notify ``admin_chat`` if set, and write one audit row per finding. If the delete fails
(no admin right, or older than 48 hours) nothing is announced as removed.

Low confidence or ``alert`` mode: an alert to ``admin_chat`` if set, otherwise nothing is
posted (the audit row is still written).
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass, field

from ossdlp.connectors.shared import MARKER
from ossdlp.connectors.slack.config import Mode
from ossdlp.scanner import Finding, scan
from ossdlp.store import Store

from . import notices
from .client import BotApi, TelegramError
from .config import TelegramConfig

log = logging.getLogger(__name__)
TOOL = "telegram"
GROUP_TYPES = {"group", "supergroup"}


@dataclass
class TgResult:
    action: str  # ignored | clean | removed | remove_failed | alerted
    reason: str = ""
    findings: list[Finding] = field(default_factory=list)
    vault_id: str | None = None


@dataclass(frozen=True)
class _Msg:
    chat_id: str
    chat_title: str
    message_id: int
    edit_date: int | None
    thread_id: int | None
    user_id: str | None
    author: str
    text: str

    @property
    def edited(self) -> bool:
        return self.edit_date is not None


def _author(m: dict) -> tuple[str | None, str]:
    u = m.get("from") or {}
    if m.get("sender_chat"):  # anonymous admin or a linked channel posting in the group
        sc = m["sender_chat"]
        return None, sc.get("title") or "an anonymous admin"
    name = " ".join(x for x in (u.get("first_name"), u.get("last_name")) if x) or (
        f"@{u['username']}" if u.get("username") else "someone"
    )
    return (str(u["id"]) if u.get("id") is not None else None), name


class TelegramGuard:
    def __init__(
        self, config: TelegramConfig, store: Store, api: BotApi, *, bot_id: int | None = None
    ):
        self.config = config
        self.store = store
        self.api = api
        self.bot_id = bot_id

    def _parse(self, update: dict) -> _Msg | str:
        m = update.get("message") or update.get("edited_message")
        if not m:
            return "not a message update"
        chat = m.get("chat") or {}
        if chat.get("type") not in GROUP_TYPES:
            return f"chat type {chat.get('type')}"
        frm = m.get("from") or {}
        if frm.get("is_bot") or (self.bot_id is not None and frm.get("id") == self.bot_id):
            return "bot message"
        # Bots never receive other bots' messages (Telegram FAQ), so the guard's own notices
        # cannot loop back; the marker check is a second line of defence.
        text = m.get("text") or m.get("caption") or ""
        if text.lstrip().startswith(MARKER):
            return "marker"
        user_id, author = _author(m)
        return _Msg(
            chat_id=str(chat["id"]),
            chat_title=chat.get("title") or str(chat["id"]),
            message_id=int(m["message_id"]),
            edit_date=m.get("edit_date") if "edited_message" in update else None,
            thread_id=m.get("message_thread_id") if m.get("is_topic_message") else None,
            user_id=user_id,
            author=author,
            text=text,
        )

    def _remember_names(self, m: _Msg) -> None:
        from ossdlp.store.names import NameCache

        cache = NameCache(self.store.audit.db_path)
        cache.put(m.chat_id, "telegram_chat", m.chat_title)
        if m.user_id:
            cache.put(m.user_id, "telegram_user", m.author)

    def handle_update(self, update: dict) -> TgResult:
        parsed = self._parse(update)
        if isinstance(parsed, str):
            return TgResult("ignored", parsed)
        m = parsed
        mode = self.config.mode_for(m.chat_id)
        if mode is Mode.OFF:
            return TgResult("ignored", "chat off")
        findings = scan(m.text)
        if not findings:
            return TgResult("clean")
        # Dedupe on (chat, message, edit_date): a redelivered update never acts twice, a
        # later edit with a new secret does.
        fps = sorted(self.store.audit.fingerprint(f.fingerprint_input()) for f in findings)
        if not self.store.events.claim(
            tool=TOOL,
            workspace=m.chat_id,
            channel=m.chat_id,
            message_ts=f"{m.message_id}:{m.edit_date or 0}",
            content_digest=self.store.audit.fingerprint("\n".join(fps)),
            source_event_id=str(update.get("update_id"))
            if update.get("update_id") is not None
            else None,
        ):
            return TgResult("ignored", "already handled", findings)
        try:
            self._remember_names(m)
        except Exception:  # display names only
            log.debug("could not cache telegram names", exc_info=True)

        if mode is Mode.AUTO and any(f.is_high for f in findings):
            return self._remove(m, findings)
        return self._alert(m, findings, "alert mode" if mode is Mode.ALERT else "low confidence")

    # Actions -------------------------------------------------------------

    def _audit(
        self, m: _Msg, findings: Sequence[Finding], action: str, result: str, detail: str
    ) -> None:
        for f in findings:
            self.store.audit.record(
                tool=TOOL,
                workspace=m.chat_id,
                channel=m.chat_id,
                user=m.user_id,
                entity_type=f.entity_type,
                action=action,
                result=result,
                masked_snippet=f.masked,
                raw_value=f.fingerprint_input(),
                detail=detail,
            )

    def _admin_post(self, text: str) -> str | None:
        if not self.config.admin_chat:
            return "no_admin_chat"
        try:
            self.api.send_message(self.config.admin_chat, text)
        except TelegramError as e:
            log.error("admin_chat notice failed: %s", e.short)
            return f"admin_chat_error:{e.code}"
        return None

    def _remove(self, m: _Msg, findings: list[Finding]) -> TgResult:
        vault_id = self.store.vault.put(
            m.text, tool=TOOL, workspace=m.chat_id, channel=m.chat_id,
            message_ts=str(m.message_id), user=m.user_id,
        )  # fmt: skip
        try:
            self.api.delete_message(m.chat_id, m.message_id)
        except TelegramError as e:
            self.store.vault.discard(vault_id)
            log.error("deleteMessage failed in %s msg %s: %s", m.chat_id, m.message_id, e.short)
            link = notices.message_link(m.chat_id, m.message_id)
            err = self._admin_post(
                notices.remove_failed_text(m.author, m.chat_title, findings, e.description, link)
            )
            detail = f"delete_error:{e.code} {e.description}"[:200]
            if err:
                detail += f" {err}"
            self._audit(m, findings, "remove", "delete_failed", detail)
            return TgResult("remove_failed", e.short, findings)

        problems: list[str] = []
        try:
            self.api.send_message(
                m.chat_id,
                notices.removed_notice(m.author, findings, edited=m.edited),
                thread_id=m.thread_id,
            )
        except TelegramError as e:
            problems.append(f"notice_error:{e.code}")
        if m.user_id:
            try:
                self.api.send_message(
                    m.user_id, notices.dm_note(m.chat_title, findings, self.store.vault.expiry_days)
                )
            except TelegramError as e:
                # 403: the author never started a chat with the bot, so it may not DM them.
                log.info("could not DM author %s (%s); skipped", m.user_id, e.short)
                problems.append("dm_skipped" if e.code == 403 else f"dm_error:{e.code}")
        if self.config.admin_chat:
            err = self._admin_post(
                notices.removed_admin_text(m.author, m.chat_title, findings, vault_id)
            )
            if err:
                problems.append(err)
        detail = " ".join([f"vault:{vault_id}", *problems])
        if m.thread_id is not None:
            detail += f" topic:{m.thread_id}"
        if m.edited:
            detail += " edited"
        self._audit(m, findings, "remove", "ok", detail)
        return TgResult("removed", " ".join(problems), findings, vault_id)

    def _alert(self, m: _Msg, findings: list[Finding], why: str) -> TgResult:
        link = notices.message_link(m.chat_id, m.message_id)
        err = self._admin_post(notices.alert_text(m.author, m.chat_title, findings, why, link))
        if err == "no_admin_chat":
            detail, result = f"{why}; no admin_chat set, logged only", "ok"
        elif err:
            detail, result = f"{why} {err}", "failed"
        else:
            detail, result = why, "ok"
        self._audit(m, findings, "alert", result, detail)
        return TgResult("alerted", why, findings)
