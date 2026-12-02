"""The Slack guard: decides what to do with one message event and does it.

Kept free of Bolt so it can be tested with a fake client. For each message:

1. Ignore what is not a person's message (bot posts, our own reposts, deletions, joins).
2. Scan the text.
3. Channel in ``auto`` and a high-confidence finding: store the original in the vault,
   delete it with the admin user token, repost a masked notice in the same place (same
   thread for replies), send the poster a private note, write one audit row per finding.
   If the delete fails, nothing is announced as removed: the vault copy is dropped, the
   admin channel is told why, and the failure is audited.
4. Otherwise (low confidence, or channel in ``alert``): post an alert to the admin
   channel only.

Direct messages (``channel_type`` im / mpim) reach the app only through the installing
admin's USER event subscription, so they are DMs the admin is in. Config key ``dms``:

- the admin's own message with a high-confidence finding (``dms: auto``): vault, delete
  with the admin token, post a masked notice in the same conversation with the admin
  token (the bot is not a member of the admin's DMs), then the bot DMs the admin a
  rotate-this-key note. Vault and audit work exactly as in channels.
- a message from anyone else: it is their private conversation with the admin, so v0
  only alerts the admin channel and never deletes it.

No loops: every message the guard posts with the admin token starts with
``notices.MARKER`` and its ts is stored, and both are skipped when they come back.

Restore (``restore``) sends a removed original back to its author in a private DM from
the bot. It is never reposted to the channel: a bot cannot post as the author, and a
public repost would re-expose the value to everyone.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass, field

from ossdlp.scanner import Finding, scan
from ossdlp.store import Store, VaultError

from . import notices
from .client import SlackActionError, SlackClient
from .config import Mode, SlackConfig

log = logging.getLogger(__name__)

TOOL = "slack"
# Subtypes that carry a person's own text. Everything else (message_deleted,
# channel_join, bot_message, ...) is ignored.
SCANNED_SUBTYPES = {None, "thread_broadcast", "file_share", "me_message"}


_SLACK_LINK = re.compile(r"<([^<>|@#!][^<>|]*)(?:\|([^<>]*))?>")


def slack_plain_text(text: str) -> str:
    """Undo Slack's message encoding before scanning.

    Slack sends ``&``, ``<`` and ``>`` as entities and wraps links and emails as
    ``<url|label>`` / ``<mailto:a@b|a@b>``. A connection URL such as
    ``postgres://u:pw@host.tld/db`` can arrive with the ``pw@host.tld`` part wrapped as a
    mailto link, which would hide the password from the scanner. Mentions (``<@U..>``,
    ``<#C..>``, ``<!here>``) are left alone. The vault still stores the text as received.
    """

    def unwrap(m: re.Match[str]) -> str:
        target, label = m.group(1), m.group(2)
        if label is None:
            return target
        if target.startswith("mailto:"):
            return label
        if label in (target, re.sub(r"^[a-z][a-z0-9+.-]*://", "", target)):
            return target
        return f"{target} {label}"

    plain = _SLACK_LINK.sub(unwrap, text)
    return plain.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")


@dataclass
class GuardResult:
    action: str  # ignored | clean | removed | remove_failed | alerted
    reason: str = ""
    findings: list[Finding] = field(default_factory=list)
    vault_id: str | None = None


@dataclass(frozen=True)
class _Message:
    channel: str
    user: str
    text: str
    ts: str
    thread_ts: str | None
    edited: bool
    workspace: str | None
    is_dm: bool = False

    @property
    def reply_thread(self) -> str | None:
        """thread_ts to post into: set for replies, None for top-level and thread parents."""
        if self.thread_ts and self.thread_ts != self.ts:
            return self.thread_ts
        return None


class SlackGuard:
    def __init__(
        self,
        config: SlackConfig,
        store: Store,
        client: SlackClient,
        *,
        bot_user_id: str | None = None,
        bot_id: str | None = None,
        workspace: str | None = None,
        admin_user_id: str | None = None,
        names: object | None = None,
    ):
        self.config = config
        self.store = store
        self.client = client
        self.bot_user_id = bot_user_id
        self.bot_id = bot_id
        self.workspace = workspace
        self.admin_user_id = admin_user_id
        # Optional SlackNames, used to say "in your DM (notes to self)" in alerts.
        self.names = names

    # Event parsing -------------------------------------------------------

    def _parse(self, event: dict, team_id: str | None) -> _Message | str:
        """Return the message to scan, or a string saying why it is ignored."""
        if event.get("type", "message") != "message":
            return "not a message event"
        subtype = event.get("subtype")
        edited = subtype == "message_changed"
        if edited:
            msg = event.get("message") or {}
            if msg.get("subtype") not in SCANNED_SUBTYPES:
                return f"edited message subtype {msg.get('subtype')}"
        elif subtype in SCANNED_SUBTYPES:
            msg = event
        else:
            return f"subtype {subtype}"

        if msg.get("bot_id") or msg.get("subtype") == "bot_message":
            return "bot message"
        if self.bot_id and msg.get("bot_id") == self.bot_id:
            return "own message"
        user = msg.get("user")
        if not user:
            return "no user"
        if self.bot_user_id and user == self.bot_user_id:
            return "own message"
        channel = event.get("channel") or msg.get("channel")
        ts = msg.get("ts")
        if not channel or not ts:
            return "missing channel or ts"
        channel_type = event.get("channel_type") or msg.get("channel_type")
        # Without channel_type, fall back on the id: DM channel ids start with D.
        is_dm = channel_type in ("im", "mpim") if channel_type else str(channel).startswith("D")
        return _Message(
            channel=channel,
            user=user,
            text=msg.get("text") or "",
            ts=ts,
            thread_ts=msg.get("thread_ts"),
            edited=edited,
            workspace=event.get("team") or msg.get("team") or team_id or self.workspace,
            is_dm=is_dm,
        )

    def _first_time(self, m: _Message, findings: Sequence[Finding], event_id: str | None) -> bool:
        """Socket Mode can redeliver events (also after a restart), and message_changed
        fires for link unfurls with unchanged text. Claim the message in the database
        before acting, keyed on Slack's event_id and on (channel, ts, findings)."""
        fps = sorted(self.store.audit.fingerprint(f.fingerprint_input()) for f in findings)
        digest = self.store.audit.fingerprint("\n".join(fps))
        return self.store.events.claim(
            tool=TOOL,
            workspace=m.workspace,
            channel=m.channel,
            message_ts=m.ts,
            content_digest=digest,
            source_event_id=event_id,
        )

    # Entry point ---------------------------------------------------------

    def handle_event(
        self, event: dict, team_id: str | None = None, event_id: str | None = None
    ) -> GuardResult:
        """Handle one message event. ``event_id`` is the envelope's ``event_id``."""
        parsed = self._parse(event, team_id)
        if isinstance(parsed, str):
            return GuardResult("ignored", parsed)
        m = parsed
        if self.store.events.was_posted(
            tool=TOOL, workspace=m.workspace, channel=m.channel, ts=m.ts
        ):
            return GuardResult("ignored", "own repost")
        # The marker is only trusted on the admin's messages: the guard posts as the admin,
        # and nobody else can, so a marker typed by someone else does not skip the scan.
        is_admin = self.admin_user_id is not None and m.user == self.admin_user_id
        if is_admin and m.text.lstrip().startswith(notices.MARKER):
            return GuardResult("ignored", "marker")

        if m.is_dm:
            mode = self.config.dms
            if mode is Mode.OFF:
                return GuardResult("ignored", "dms off")
        else:
            mode = self.config.mode_for(m.channel)
            if mode is Mode.OFF:
                return GuardResult("ignored", "channel off")
        findings = scan(slack_plain_text(m.text))
        if not findings:
            return GuardResult("clean")
        if not self._first_time(m, findings, event_id):
            return GuardResult("ignored", "already handled", findings)

        high = any(f.is_high for f in findings)
        if m.is_dm:
            if mode is Mode.AUTO and high and is_admin:
                return self._remove_dm(m, findings)
            if mode is Mode.ALERT:
                why = "dms are in alert mode"
            elif not is_admin:
                why = "direct message from someone else, v0 only alerts"
            else:
                why = "low confidence"
            return self._alert(m, findings, why)

        if mode is Mode.AUTO and high:
            return self._remove(m, findings)
        why = "channel is in alert mode" if mode is Mode.ALERT else "low confidence"
        return self._alert(m, findings, why)

    # Actions -------------------------------------------------------------

    def _audit(self, m: _Message, findings: Sequence[Finding], action: str, result: str,
               detail: str | None) -> None:  # fmt: skip
        for f in findings:
            self.store.audit.record(
                tool=TOOL,
                workspace=m.workspace,
                channel=m.channel,
                user=m.user,
                entity_type=f.entity_type,
                action=action,
                result=result,
                masked_snippet=f.masked,
                raw_value=f.fingerprint_input(),
                detail=detail,
            )

    def _admin_post(self, text: str) -> str | None:
        """Post to the admin channel. Returns an error code, or None on success."""
        if not self.config.admin_channel:
            log.warning("no admin_channel configured; alert not posted")
            return "no_admin_channel"
        try:
            self.client.post_message(self.config.admin_channel, text)
        except SlackActionError as e:
            log.error("admin alert failed: %s", e.code)
            return e.code
        return None

    def _vault_and_delete(self, m: _Message, findings: list[Finding]) -> str | GuardResult:
        """Store the original, then delete it. Returns the vault id, or the failure result
        (vault copy dropped, admin told, failure audited)."""
        vault_id = self.store.vault.put(
            m.text,
            tool=TOOL,
            workspace=m.workspace,
            channel=m.channel,
            message_ts=m.ts,
            user=m.user,
        )
        try:
            self.client.delete_message(m.channel, m.ts)
        except SlackActionError as e:
            self.store.vault.discard(vault_id)
            log.error("delete failed in %s ts=%s: %s", m.channel, m.ts, e.code)
            admin_err = self._admin_post(
                notices.remove_failed_admin_text(m.user, m.channel, m.ts, findings, e.code)
            )
            detail = f"delete_error:{e.code}"
            if admin_err:
                detail += f" admin_alert_error:{admin_err}"
            if m.is_dm:
                detail += " dm"
            self._audit(m, findings, "remove", "delete_failed", detail)
            return GuardResult("remove_failed", e.code, findings)
        return vault_id

    def _remove(self, m: _Message, findings: list[Finding]) -> GuardResult:
        outcome = self._vault_and_delete(m, findings)
        if isinstance(outcome, GuardResult):
            return outcome
        vault_id = outcome

        problems: list[str] = []
        try:
            self.client.post_message(
                m.channel, notices.repost_text(m.user, findings, edited=m.edited), m.reply_thread
            )
        except SlackActionError as e:
            problems.append(f"repost_error:{e.code}")
        try:
            self.client.post_ephemeral(
                m.channel,
                m.user,
                notices.ephemeral_text(findings, self.store.vault.expiry_days),
                m.reply_thread,
            )
        except SlackActionError as e:
            problems.append(f"ephemeral_error:{e.code}")
        if self.config.admin_channel:
            err = self._admin_post(
                notices.removed_admin_text(m.user, m.channel, findings, vault_id)
            )
            if err:
                problems.append(f"admin_alert_error:{err}")

        detail = " ".join([f"vault:{vault_id}", *problems])
        if m.edited:
            detail += " edited"
        self._audit(m, findings, "remove", "ok", detail)
        return GuardResult("removed", " ".join(problems), findings, vault_id)

    def _remove_dm(self, m: _Message, findings: list[Finding]) -> GuardResult:
        """The admin's own DM: delete, masked notice as the admin, bot note to the admin."""
        outcome = self._vault_and_delete(m, findings)
        if isinstance(outcome, GuardResult):
            return outcome
        vault_id = outcome

        problems: list[str] = []
        try:
            ts = self.client.post_message_as_admin(
                m.channel, notices.dm_repost_text(findings, edited=m.edited), m.reply_thread
            )
            if ts:
                self.store.events.record_posted(
                    tool=TOOL, workspace=m.workspace, channel=m.channel, ts=ts
                )
        except SlackActionError as e:
            problems.append(f"repost_error:{e.code}")
        try:
            # A user id as the channel posts to the bot's DM with that user.
            self.client.post_message(
                m.user, notices.dm_note_text(findings, self.store.vault.expiry_days)
            )
        except SlackActionError as e:
            problems.append(f"note_error:{e.code}")
        if self.config.admin_channel:
            err = self._admin_post(notices.dm_removed_admin_text(m.user, findings, vault_id))
            if err:
                problems.append(f"admin_alert_error:{err}")

        detail = " ".join([f"vault:{vault_id}", "dm", *problems])
        if m.edited:
            detail += " edited"
        self._audit(m, findings, "remove", "ok", detail)
        return GuardResult("removed", " ".join(problems), findings, vault_id)

    def _where(self, m: _Message) -> str:
        if not m.is_dm:
            return f"in <#{m.channel}>"
        label = None
        if self.names is not None:
            try:
                label = self.names.conversations([m.channel]).get(m.channel)  # type: ignore[attr-defined]
            except Exception:
                label = None
        return notices.dm_where(label, author_is_admin=m.user == self.admin_user_id)

    def _permalink(self, m: _Message) -> str | None:
        permalink = getattr(self.client, "permalink", None)
        if permalink is None:
            return None
        # The bot is not in the admin's DMs, so ask with the admin token first there.
        order = (True, False) if m.is_dm else (False,)
        for as_admin in order:
            link = permalink(m.channel, m.ts, as_admin=as_admin)
            if link:
                return link
        return None

    def _alert(self, m: _Message, findings: list[Finding], why: str) -> GuardResult:
        text = notices.alert_admin_text(m.user, self._where(m), findings, why, self._permalink(m))
        err = self._admin_post(text)
        detail = why + (f" admin_alert_error:{err}" if err else "")
        self._audit(m, findings, "alert", "failed" if err else "ok", detail)
        return GuardResult("alerted", why, findings)

    # Restore -------------------------------------------------------------

    def restore(self, vault_id: str, actor: str, reason: str) -> GuardResult:
        """Send a removed original privately to its author (DM from the bot).

        The unlock itself is logged by the vault (needs actor and reason); the restore
        writes its own access log row with the outcome. Neither goes in the detection
        audit log.
        """
        entry = self.store.vault.unlock(vault_id, actor, reason, tool=TOOL)
        if not entry.user:
            raise VaultError("vault entry has no author to restore to")
        text = notices.restore_dm_text(entry.channel or "", actor, reason, entry.text)
        detail = f"mode:notify_author author:{entry.user} channel:{entry.channel}"
        try:
            # A user id as the channel posts to the bot's DM with that user.
            self.client.post_message(entry.user, text)
        except SlackActionError as e:
            self.store.access.record(
                tool=TOOL,
                actor=actor,
                action="restore",
                result="failed",
                target=f"vault:{vault_id}",
                reason=reason,
                detail=f"{detail} error:{e.code}",
            )
            return GuardResult("restore_failed", e.code, vault_id=vault_id)
        self.store.access.record(
            tool=TOOL,
            actor=actor,
            action="restore",
            result="ok",
            target=f"vault:{vault_id}",
            reason=reason,
            detail=detail,
        )
        return GuardResult("restored", "sent privately to author", vault_id=vault_id)
