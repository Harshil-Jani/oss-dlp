"""Telegram message texts (parse_mode HTML). Only masked previews, never the original."""

from __future__ import annotations

from collections.abc import Sequence
from html import escape

from ossdlp.connectors.shared import GUIDANCE, MARKER, describe
from ossdlp.scanner import Finding


def _code(s: str) -> str:
    return f"<code>{escape(s)}</code>"


def what(findings: Sequence[Finding]) -> str:
    return describe(findings, code=_code)


def message_link(chat_id: str, message_id: int) -> str | None:
    """t.me link for supergroup messages (chat ids -100...). Basic groups have none."""
    cid = str(chat_id)
    if cid.startswith("-100") and cid[4:].isdigit():
        return f"https://t.me/c/{cid[4:]}/{message_id}"
    return None


def removed_notice(author: str, findings: Sequence[Finding], *, edited: bool = False) -> str:
    kind = "an edited message" if edited else "a message"
    return f"{MARKER} Removed {kind} from {escape(author)}: it contained {what(findings)}."


def dm_note(chat_title: str, findings: Sequence[Finding], expiry_days: int) -> str:
    seen: list[str] = []
    for f in findings:
        if f.entity_type not in seen:
            seen.append(f.entity_type)
    steps = "\n".join(f"• {escape(GUIDANCE.get(t, 'Rotate or revoke it now.'))}" for t in seen)
    return (
        f"I removed your message in {escape(chat_title)} because it contained "
        f"{what(findings)}.\nWhat to do now:\n{steps}\n"
        f"The original is kept encrypted for {expiry_days} days for audit and then deleted."
    )


WHY = {
    "alert mode": "Alert mode: nothing was deleted.",
    "low confidence": "Low confidence, so nothing was deleted.",
}


def alert_text(
    author: str, chat_title: str, findings: Sequence[Finding], why: str, link: str | None
) -> str:
    text = (
        f"{escape(author)} posted {what(findings)} in {escape(chat_title)}. "
        f"{WHY.get(why, escape(why))}"
    )
    if link:
        text += f' <a href="{escape(link)}">Open message</a>'
    return text


def removed_admin_text(
    author: str, chat_title: str, findings: Sequence[Finding], vault_id: str
) -> str:
    return (
        f"Removed a message from {escape(author)} in {escape(chat_title)}: {what(findings)}. "
        f"Vault id <code>{vault_id}</code>."
    )


def remove_failed_text(
    author: str, chat_title: str, findings: Sequence[Finding], error: str, link: str | None
) -> str:
    text = (
        f"Could not remove a message from {escape(author)} in {escape(chat_title)} "
        f"containing {what(findings)}. Telegram said: {escape(error)}. The bot must be an "
        "admin with the Delete messages right, and messages older than 48 hours cannot be "
        "deleted by bots."
    )
    if link:
        text += f' <a href="{escape(link)}">Open message</a>'
    return text
