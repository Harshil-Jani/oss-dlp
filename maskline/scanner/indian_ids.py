"""Detectors for Aadhaar, PAN and payment card numbers.

Rules (see docs/DETECTION.md):
- A number whose checksum fails is not reported at all.
- Aadhaar and card numbers are high confidence only when the checksum passes AND the
  number is written in its usual grouping or a context word is nearby. Otherwise low.
- PAN has no public checksum; a match on the format plus a valid 4th-character holder
  type is high confidence.
"""

from __future__ import annotations

import re
from collections.abc import Iterator

from .checksums import luhn_valid, verhoeff_valid
from .finding import Confidence, Finding
from .masking import mask_digits

CONTEXT_WINDOW = 40

_AADHAAR_CONTEXT = re.compile(r"(?i)\b(aadhaa?r|adhaar|uidai|uid|enrol?ment)\b|आधार")
_CARD_CONTEXT = re.compile(
    r"(?i)\b(card|credit|debit|visa|master\s?card|amex|american express|rupay|discover|"
    r"diners|cvv|cvc|expiry|exp|valid thru)\b"
)

# 12 digits, first digit 2-9, optionally grouped 4-4-4 with one consistent separator.
# Lookarounds stop a match inside a longer digit run (for example a card number).
_AADHAAR = re.compile(
    r"(?<![0-9A-Za-z+])(?<!\d[ -])([2-9]\d{3})([ -]?)(\d{4})\2(\d{4})(?![ -]?\d)(?![A-Za-z])"
)

# "91" followed by an Indian mobile number (starts 6-9).
_MOBILE_WITH_COUNTRY_CODE = re.compile(r"91[6-9]\d{9}")

# PAN: AAAAA9999A, 4th character is the holder type.
_PAN = re.compile(r"(?<![0-9A-Za-z])([A-Z]{3}[ABCFGHJLPTK][A-Z]\d{4}[A-Z])(?![0-9A-Za-z])")

# 13-19 digits, optionally separated by single spaces or hyphens.
_CARD = re.compile(r"(?<![0-9A-Za-z+])(?<!\d[ -])(\d(?:[ -]?\d){12,18})(?![ -]?\d)(?![A-Za-z])")

# Usual print groupings: 4-4-4-4 (Visa, Mastercard, RuPay), 4-6-5 (Amex), 4-6-4 (Diners),
# 4-4-4-4-3 (19-digit), 4-4-4-1 (13-digit Visa).
_CARD_GROUPINGS = {
    (4, 4, 4, 4),
    (4, 6, 5),
    (4, 6, 4),
    (4, 4, 4, 4, 3),
    (4, 4, 4, 1),
    (4, 4, 4, 4, 2),
}


# YYYYMMDDhhmmss written without separators.
_TIMESTAMP = re.compile(r"(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{6}")


def _near(pattern: re.Pattern[str], text: str, start: int, end: int) -> bool:
    window = text[max(0, start - CONTEXT_WINDOW) : end + CONTEXT_WINDOW]
    return pattern.search(window) is not None


def _card_grouped(raw: str) -> bool:
    seps = {ch for ch in raw if not ch.isdigit()}
    if len(seps) != 1:
        return False
    groups = tuple(len(g) for g in re.split(r"[ -]", raw))
    return groups in _CARD_GROUPINGS


def _card_brand_prefix(digits: str) -> bool:
    """Major networks (Amex 34/37, Visa 4, Mastercard 51-55 / 2221-2720, RuPay and
    Discover 6, Diners 36/38) start with 2-6."""
    return digits[0] in "23456"


def find_indian_ids(text: str) -> Iterator[Finding]:
    for m in _AADHAAR.finditer(text):
        raw = m.group(0)
        digits = m.group(1) + m.group(3) + m.group(4)
        if not verhoeff_valid(digits):
            continue
        grouped = m.group(2) != ""
        high = grouped or _near(_AADHAAR_CONTEXT, text, m.start(), m.end())
        if not high and _MOBILE_WITH_COUNTRY_CODE.fullmatch(digits):
            continue  # 91 + 10-digit mobile, far more likely a phone number than an Aadhaar
        yield Finding(
            entity_type="aadhaar",
            start=m.start(),
            end=m.end(),
            confidence=Confidence.HIGH if high else Confidence.LOW,
            masked=mask_digits(raw),
            masked_short=mask_digits(raw),
            value=raw,
        )

    for m in _PAN.finditer(text):
        raw = m.group(1)
        masked = mask_digits(raw)
        yield Finding(
            entity_type="pan",
            start=m.start(1),
            end=m.end(1),
            confidence=Confidence.HIGH,
            masked=masked,
            masked_short=masked,
            value=raw,
        )

    for m in _CARD.finditer(text):
        raw = m.group(1)
        digits = "".join(ch for ch in raw if ch.isdigit())
        if not (13 <= len(digits) <= 19) or not luhn_valid(digits):
            continue
        if len(set(digits)) == 1:  # 0000000000000 style fillers
            continue
        if not _card_brand_prefix(digits):
            continue  # also drops 13-digit millisecond timestamps, which start with 1
        if raw.isdigit() and _TIMESTAMP.fullmatch(raw):
            continue
        high = _card_grouped(raw) or _near(_CARD_CONTEXT, text, m.start(1), m.end(1))
        yield Finding(
            entity_type="card_number",
            start=m.start(1),
            end=m.end(1),
            confidence=Confidence.HIGH if high else Confidence.LOW,
            masked=mask_digits(raw),
            masked_short=mask_digits(raw),
            value=raw,
        )
