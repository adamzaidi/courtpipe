"""Hand check of 50 extracted passages, and the gate that decides whether to continue.

The audit sheet holds opinion ids and passage text, so it is written only under the
gitignored `data/semantic/` directory and is never committed.
"""

from __future__ import annotations

import csv
import random
from pathlib import Path
from typing import Any, Iterable, Sequence

from analysis.pred_metrics import wilson_interval

AUDIT_SEED = 20261231
AUDIT_N = 50
PASSAGE_CORRECT_MIN = 45
OUTCOME_CORRECT_MIN = 45
DEFAULT_AUDIT_DIR = Path("data/semantic/audit")

SHEET_COLUMNS = (
    "row",
    "opinion_id",
    "circuit",
    "year",
    "passage",
    "quote_heavy",
    "boilerplate",
    "outcome_auto",
    "passage_correct",
    "quote_flag_correct",
    "outcome_correct",
    "notes",
)
YES = {"y", "yes", "1", "true"}


def draw_audit_rows(records: Sequence[dict[str, Any]], n: int = AUDIT_N, seed: int = AUDIT_SEED) -> list[dict[str, Any]]:
    """Simple random draw of n sampled opinions, including those where no passage was found."""
    ordered = sorted(records, key=lambda r: str(r.get("opinion_id")))
    picked = random.Random(seed).sample(ordered, min(n, len(ordered)))
    rows = []
    for i, rec in enumerate(picked, start=1):
        rows.append(
            {
                "row": i,
                "opinion_id": rec.get("opinion_id"),
                "circuit": rec.get("circuit"),
                "year": rec.get("year"),
                "passage": rec.get("passage") or "[NO PASSAGE FOUND]",
                "quote_heavy": rec.get("quote_heavy"),
                "boilerplate": rec.get("boilerplate"),
                "outcome_auto": rec.get("outcome"),
                "passage_correct": "",
                "quote_flag_correct": "",
                "outcome_correct": "",
                "notes": "",
            }
        )
    return rows


def write_audit_sheet(rows: Iterable[dict[str, Any]], path: Path) -> Path:
    path = Path(path)
    if "data/semantic" not in path.resolve().as_posix():
        raise ValueError("audit sheets hold case-level data and must live under data/semantic/")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=SHEET_COLUMNS)
        w.writeheader()
        for r in rows:
            w.writerow({c: r.get(c, "") for c in SHEET_COLUMNS})
    return path


def _count(rows: Sequence[dict[str, Any]], col: str) -> tuple[int, int]:
    marked = [str(r.get(col, "")).strip().lower() for r in rows]
    return sum(1 for m in marked if m in YES), sum(1 for m in marked if m)


def score_audit(rows: Sequence[dict[str, Any]], n_required: int = AUDIT_N) -> dict[str, Any]:
    """Passage gate: at least 45 of 50 rows marked correct. A blank or unjudgeable row counts as wrong.

    The outcome tag is scored on the same rows. Outcome comparisons run only if at least
    45 of 50 outcome tags are right.
    """
    rows = list(rows)
    p_ok, p_marked = _count(rows, "passage_correct")
    o_ok, _ = _count(rows, "outcome_correct")
    q_ok, q_marked = _count(rows, "quote_flag_correct")
    complete = len(rows) == n_required
    return {
        "rows": len(rows),
        "complete": complete,
        "passage_correct": p_ok,
        "passage_marked": p_marked,
        "passage_wilson95": wilson_interval(p_ok, len(rows)) if rows else None,
        "passage_gate_passed": complete and p_ok >= PASSAGE_CORRECT_MIN,
        "outcome_correct": o_ok,
        "outcome_gate_passed": complete and o_ok >= OUTCOME_CORRECT_MIN,
        "quote_flag_correct": q_ok,
        "quote_flag_marked": q_marked,
    }
