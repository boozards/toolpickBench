"""Base protocol and shared utilities for all web extraction backends."""

from __future__ import annotations

import math
from typing import Protocol

from toolpick_eval.models import ExtractorResult


def estimate_tokens(text: str) -> int:
    """Deterministic ~4 chars/token estimate for cross-vendor token overhead comparison."""
    if not text:
        return 0
    return int(math.ceil(len(text) / 4.0))


class BaseExtractor(Protocol):
    name: str

    async def extract(self, url: str, objective: str = "") -> ExtractorResult:
        """Fetch and extract rendered content from `url` within bounded timeout."""
        ...
