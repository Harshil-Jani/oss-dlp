"""Run every detector and resolve overlapping matches."""

from __future__ import annotations

from .finding import Finding
from .indian_ids import find_indian_ids
from .secrets import find_secrets


def _resolve_overlaps(candidates: list[Finding]) -> list[Finding]:
    """Keep the strongest finding where matches overlap: high before low, then longest."""
    ordered = sorted(candidates, key=lambda f: (not f.is_high, -(f.end - f.start), f.start))
    kept: list[Finding] = []
    for f in ordered:
        if all(f.end <= k.start or f.start >= k.end for k in kept):
            kept.append(f)
    return sorted(kept, key=lambda f: f.start)


def scan(text: str) -> list[Finding]:
    """Return every sensitive value found in ``text``, ordered by position."""
    if not text:
        return []
    candidates = [*find_secrets(text), *find_indian_ids(text)]
    return _resolve_overlaps(candidates)
