"""Find the passage where an opinion states the Rule 12(b)(6) plausibility standard.

Rules are fixed in docs/semantic/SPEC.md. The hand check of 50 passages decides
whether the extractor is good enough to continue.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, asdict
from typing import Any

TWOMBLY_RE = re.compile(r"\bTwombly\b|550\s+U\.\s?S\.\s+544", re.I)
IQBAL_RE = re.compile(r"\bIqbal\b|556\s+U\.\s?S\.\s+662", re.I)
RULE_12B6_RE = re.compile(r"12\s*\(\s*b\s*\)\s*\(\s*6\s*\)|failure to state a claim", re.I)
MTD_RE = re.compile(r"motion[s]? to dismiss", re.I)

# Phrases that mark a statement of the pleading standard. Each distinct hit adds one point.
STANDARD_PHRASES = tuple(
    re.compile(p, re.I)
    for p in (
        r"plausib",
        r"on its face",
        r"sufficient factual matter",
        r"reasonable inference",
        r"speculative level",
        r"threadbare recitals?",
        r"formulaic recitation",
        r"(legal )?conclusions?\b.{0,40}\bnot (entitled|bound)",
        r"accept(s|ed)? as true",
        r"light most favorable",
        r"short and plain statement",
        r"8\s*\(\s*a\s*\)\s*\(\s*2\s*\)",
        r"(to )?survive a motion to dismiss",
    )
)

MIN_STANDARD_HITS = 2
QUOTE_HEAVY_SHARE = 0.5
LONG_PASSAGE_WORDS = 400

_CITE_RE = re.compile(
    r"\b\d{1,4}\s+(U\.\s?S\.|S\.\s?Ct\.|L\.\s?Ed\.(\s?2d)?|F\.(\s?[234]d|\.?\s?App'x)?|F\.\s?Supp\.(\s?[23]d)?)\s+\d{1,5}"
    r"(,\s*\d{1,5}(-\d{1,5})?)*(\s*\([^)]{0,40}\d{4}\))?"
)
_ID_RE = re.compile(r"\b(Id|Ibid)\.(\s+at\s+\d{1,5}(-\d{1,5})?)?", re.I)
_QUOTE_RE = re.compile(r"\"[^\"]{3,}\"|\u201c[^\u201d]{3,}\u201d")


def cites_plausibility(text: str) -> bool:
    return bool(TWOMBLY_RE.search(text or "") or IQBAL_RE.search(text or ""))


def rules_on_12b6(text: str) -> bool:
    """Coarse cohort screen. The hand check, not this regex, decides what counts."""
    return bool(RULE_12B6_RE.search(text or "") and MTD_RE.search(text or ""))


def split_paragraphs(text: str) -> list[tuple[int, int]]:
    """Character spans of paragraphs, split on blank lines."""
    spans = []
    for m in re.finditer(r"\S(?:.*?\S)?(?=\n\s*\n|\Z)", text or "", flags=re.S):
        spans.append((m.start(), m.end()))
    return spans


def quote_share(text: str) -> float:
    body = len(text.strip())
    if not body:
        return 0.0
    quoted = sum(len(m.group(0)) for m in _QUOTE_RE.finditer(text))
    return min(1.0, quoted / body)


def normalize_passage(text: str) -> str:
    """Replace reporter cites and id. cites with a placeholder and collapse whitespace."""
    out = _CITE_RE.sub("[CITE]", text)
    out = _ID_RE.sub("[CITE]", out)
    return " ".join(out.split())


@dataclass
class Passage:
    found: bool
    reason: str
    text: str = ""
    normalized: str = ""
    start: int = -1
    end: int = -1
    standard_hits: int = 0
    cites_twombly: bool = False
    cites_iqbal: bool = False
    quote_share: float = 0.0
    quote_heavy: bool = False
    long_passage: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _hits(text: str) -> int:
    return sum(1 for p in STANDARD_PHRASES if p.search(text))


def extract_standard_passage(text: str) -> Passage:
    """Highest-scoring paragraph that cites Twombly or Iqbal and states the standard.

    A paragraph qualifies when it cites Twombly or Iqbal (by name or U.S. cite) and has
    at least MIN_STANDARD_HITS standard phrases. Ties go to the earliest paragraph.
    If the qualifying paragraph is the lead-in to a block quote (ends with a colon),
    the next paragraph is joined to it.
    """
    text = text or ""
    if not text.strip():
        return Passage(found=False, reason="no_text")
    spans = split_paragraphs(text)
    best: tuple[int, int] | None = None
    best_score = 0
    for i, (s, e) in enumerate(spans):
        para = text[s:e]
        if not cites_plausibility(para):
            continue
        hits = _hits(para)
        if hits >= MIN_STANDARD_HITS and hits > best_score:
            best, best_score = (i, hits), hits
    if best is None:
        reason = "no_cite" if not cites_plausibility(text) else "no_standard_paragraph"
        return Passage(found=False, reason=reason)

    idx = best[0]
    s, e = spans[idx]
    if text[s:e].rstrip().endswith(":") and idx + 1 < len(spans):
        e = spans[idx + 1][1]
    passage = text[s:e]
    share = quote_share(passage)
    return Passage(
        found=True,
        reason="ok",
        text=passage,
        normalized=normalize_passage(passage),
        start=s,
        end=e,
        standard_hits=_hits(passage),
        cites_twombly=bool(TWOMBLY_RE.search(passage)),
        cites_iqbal=bool(IQBAL_RE.search(passage)),
        quote_share=round(share, 4),
        quote_heavy=share >= QUOTE_HEAVY_SHARE,
        long_passage=len(passage.split()) > LONG_PASSAGE_WORDS,
    )
