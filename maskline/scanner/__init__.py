"""Scanner: finds secrets and Indian ID numbers in text. Pure library, no network."""

from .engine import scan
from .finding import Confidence, Finding

__all__ = ["Confidence", "Finding", "scan"]
