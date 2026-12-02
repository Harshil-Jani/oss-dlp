"""The Finding type returned by the scanner."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum


class Confidence(StrEnum):
    HIGH = "high"
    LOW = "low"


@dataclass(frozen=True, slots=True)
class Finding:
    """One sensitive value found in a piece of text.

    ``value`` is the raw sensitive part (for a connection URL, only the password). It is
    kept out of ``repr`` so it does not end up in logs by accident. Never persist it; the
    store fingerprints it with a keyed hash instead.
    """

    entity_type: str
    start: int
    end: int
    confidence: Confidence
    masked: str
    masked_short: str
    value: str = field(repr=False)

    @property
    def span(self) -> tuple[int, int]:
        return (self.start, self.end)

    @property
    def is_high(self) -> bool:
        return self.confidence is Confidence.HIGH

    def fingerprint_input(self) -> str:
        """Normalised raw value, so the same ID typed two ways gives one fingerprint."""
        if self.entity_type in ("aadhaar", "card_number"):
            return "".join(ch for ch in self.value if ch.isdigit())
        if self.entity_type == "pan":
            return self.value.upper()
        return self.value
