"""Text of the masked repost, the private note to the poster and admin alerts.

Only masked previews ever appear here; the rest of the original message is never echoed.
"""

from __future__ import annotations

from collections.abc import Sequence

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


def describe(findings: Sequence[Finding]) -> str:
    """'an AWS key `AKIA****WXYZ` and a PAN `XXXXXX234F`'"""
    return _join([f"{label(f.entity_type)} `{f.masked_short}`" for f in findings])


def repost_text(user: str, findings: Sequence[Finding], *, edited: bool = False) -> str:
    what = "edited message" if edited else "message"
    return f"<@{user}>'s {what} was removed: it contained {describe(findings)}."


def ephemeral_text(findings: Sequence[Finding], expiry_days: int) -> str:
    seen: list[str] = []
    for f in findings:
        if f.entity_type not in seen:
            seen.append(f.entity_type)
    steps = "\n".join(f"• {GUIDANCE.get(t, 'Rotate or revoke it now.')}" for t in seen)
    return (
        f"I removed your message because it contained {describe(findings)}.\n"
        f"What to do now:\n{steps}\n"
        f"The original is kept encrypted for {expiry_days} days for audit and then deleted. "
        "Admins can only open it with a logged reason."
    )


def removed_admin_text(user: str, channel: str, findings: Sequence[Finding], vault_id: str) -> str:
    return (
        f"Removed a message from <@{user}> in <#{channel}>: {describe(findings)}. "
        f"Vault id `{vault_id}`."
    )


WHY_LINES = {
    "channel is in alert mode": "Alert mode: nothing was deleted.",
    "dms are in alert mode": "Alert mode: nothing was deleted.",
    "low confidence": "Low confidence, so nothing was deleted.",
    "direct message from someone else, v0 only alerts": (
        "It is someone else's message in a DM, so nothing was deleted."
    ),
}


def dm_where(label: str | None, *, author_is_admin: bool) -> str:
    """Where a DM finding happened, from the conversation's display label."""
    if label == "Your DM (notes to self)":
        return "in your DM (notes to self)"
    if label and label.startswith("DM with "):
        return f"in your {label}" if author_is_admin else "in a DM to the admin"
    if label and label.startswith("Group DM"):
        return (
            f"in a group DM ({label.removeprefix('Group DM: ')})"
            if ":" in label
            else "in a group DM"
        )
    return "in a direct message"


def alert_admin_text(
    user: str, where: str, findings: Sequence[Finding], why: str, link: str | None = None
) -> str:
    """'<@U> posted a GitHub token `ghp_****gU9e` in #eng. Alert mode: nothing was
    deleted. <link|Open message>'"""
    text = f"<@{user}> posted {describe(findings)} {where}. {WHY_LINES.get(why, why)}"
    if link:
        text += f" <{link}|Open message>"
    return text


def remove_failed_admin_text(
    user: str, channel: str, ts: str, findings: Sequence[Finding], error: str
) -> str:
    return (
        f"Could not remove a message from <@{user}> in <#{channel}> (message ts {ts}) "
        f"containing {describe(findings)}. Slack said `{error}`. Check that the admin user "
        "token belongs to a workspace owner or admin who is a member of this channel."
    )


def restore_dm_text(channel: str, actor: str, reason: str, original: str) -> str:
    where = f" in <#{channel}>" if channel else ""
    fenced = original.replace("```", "` ` `")
    return (
        f"An admin ({actor}) restored the message of yours that was removed{where}. "
        f"Reason given: {reason}.\n"
        "Only you can see this. If it is safe to share, you can post it again yourself.\n"
        f"```{fenced}```"
    )


def dm_repost_text(findings: Sequence[Finding], *, edited: bool = False) -> str:
    what = "this edited message" if edited else "this message"
    return (
        f"{MARKER} Removed: {what} contained {describe(findings)}. "
        "The original is locked in the vault."
    )


def dm_note_text(findings: Sequence[Finding], expiry_days: int) -> str:
    seen: list[str] = []
    for f in findings:
        if f.entity_type not in seen:
            seen.append(f.entity_type)
    steps = "\n".join(f"\u2022 {GUIDANCE.get(t, 'Rotate or revoke it now.')}" for t in seen)
    return (
        f"I removed a message of yours in a direct message because it contained "
        f"{describe(findings)}.\nWhat to do now:\n{steps}\n"
        f"The original is kept encrypted for {expiry_days} days for audit and then deleted."
    )


def dm_removed_admin_text(user: str, findings: Sequence[Finding], vault_id: str) -> str:
    return f"Removed a direct message from <@{user}>: {describe(findings)}. Vault id `{vault_id}`."
