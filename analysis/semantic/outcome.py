"""Descriptive outcome tag read from the opinion's own disposition language.

This tag groups passages for comparison. It reads the ruling, so it must never be
used as a label or feature by a prediction track (see tests/test_semantic_isolation.py).
"""

from __future__ import annotations

import re

OUTCOMES = ("granted", "granted_in_part", "denied")
TAIL_SHARE = 0.25
TAIL_MIN_CHARS = 1500

_MOTION = r"motion[s]?\s+to\s+dismiss"
_IN_PART = re.compile(
    r"granted\s+in\s+part\s+and\s+denied\s+in\s+part|denied\s+in\s+part\s+and\s+granted\s+in\s+part"
    r"|grant(s|ed)?\s+in\s+part\s+and\s+den(y|ies|ied)\s+in\s+part",
    re.I,
)
_NOT_MOOT = r"(?![^.]{0,20}\bmoot)"
_GRANTED = re.compile(
    _MOTION + r"[^.]{0,120}?\b(is|are|be|shall be|will be|hereby)\s+(hereby\s+)?granted\b" + _NOT_MOOT, re.I
)
_DENIED = re.compile(
    _MOTION + r"[^.]{0,120}?\b(is|are|be|shall be|will be|hereby)\s+(hereby\s+)?denied\b" + _NOT_MOOT, re.I
)
_GRANTS = re.compile(r"\bcourt\s+(hereby\s+)?grants\b[^.]{0,60}" + _MOTION + _NOT_MOOT, re.I)
_DENIES = re.compile(r"\bcourt\s+(hereby\s+)?denies\b[^.]{0,60}" + _MOTION + _NOT_MOOT, re.I)
_NOT_MERITS = re.compile(
    r"(granted|denied)\s+as\s+moot|\bmoot(ed)?\b[^.]{0,40}" + _MOTION
    + r"|convert(ed|s)?\b[^.]{0,60}summary\s+judgment|12\s*\(\s*d\s*\)",
    re.I,
)


def _tail(text: str) -> str:
    n = len(text)
    start = max(0, min(n - TAIL_MIN_CHARS, int(n * (1 - TAIL_SHARE))))
    return text[start:]


def tag_outcome(text: str) -> str:
    """One of OUTCOMES, or `not_merits` / `unclear`. Reads the last quarter of the opinion."""
    tail = _tail(text or "")
    if _IN_PART.search(tail):
        return "granted_in_part"
    granted = bool(_GRANTED.search(tail) or _GRANTS.search(tail))
    denied = bool(_DENIED.search(tail) or _DENIES.search(tail))
    if granted and denied:
        return "granted_in_part"
    if granted:
        return "granted"
    if denied:
        return "denied"
    if _NOT_MERITS.search(tail):
        return "not_merits"
    return "unclear"
