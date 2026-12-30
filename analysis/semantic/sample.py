"""Pilot cohort rules and the circuit-by-year stratified draw.

Inputs are candidate opinion records already on local disk. Nothing here calls
the network. The leave-out report is aggregate counts only.
"""

from __future__ import annotations

import random
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Any, Iterable

from analysis.district_circuit import APPELLATE_COURTS, DISTRICT_TO_CIRCUIT, circuit_for_district

SAMPLE_SEED = 20261230
PILOT_SIZE = 300
YEARS = tuple(range(2016, 2024))
CIRCUITS = ("ca1", "ca2", "ca3", "ca4", "ca5", "ca6", "ca7", "ca8", "ca9", "ca10", "ca11", "cadc")

# Exclusion reasons, in the order they are applied. The first that matches is recorded.
REASONS = (
    "not_district_court",
    "unknown_circuit",
    "outside_years",
    "no_text",
    "no_plausibility_cite",
    "not_12b6_ruling",
    "extra_opinion_same_docket",
)


def candidate_search_params(year: int) -> dict[str, str]:
    """CourtListener opinion-search parameters for one filing year. Built, never sent here."""
    if year not in YEARS:
        raise ValueError(f"year {year} outside {YEARS[0]}-{YEARS[-1]}")
    courts = " ".join(sorted(DISTRICT_TO_CIRCUIT))
    return {
        "type": "o",
        "q": '(Twombly OR Iqbal OR "550 U.S. 544" OR "556 U.S. 662") AND "12(b)(6)"',
        "court": courts,
        "filed_after": f"{year}-01-01",
        "filed_before": f"{year}-12-31",
        "order_by": "dateFiled asc",
    }


def _year(record: dict[str, Any]) -> int | None:
    raw = str(record.get("date_filed") or "")
    try:
        return int(raw[:4])
    except ValueError:
        return None


def exclusion_reason(record: dict[str, Any]) -> str | None:
    """First cohort rule the record fails, or None if it is eligible (before docket dedup)."""
    court = str(record.get("court_id") or "").strip().lower()
    if court in {"", "usdistct", "scotus"} or court in APPELLATE_COURTS:
        return "not_district_court"
    if circuit_for_district(court) not in CIRCUITS:
        return "unknown_circuit"
    year = _year(record)
    if year is None or year not in YEARS:
        return "outside_years"
    if not str(record.get("plain_text") or "").strip():
        return "no_text"
    if not record.get("cites_plausibility"):
        return "no_plausibility_cite"
    if not record.get("rules_on_12b6"):
        return "not_12b6_ruling"
    return None


@dataclass
class SampleResult:
    sample: list[dict[str, Any]]
    leave_out: dict[str, Any] = field(default_factory=dict)


def draw_pilot(
    records: Iterable[dict[str, Any]],
    n: int = PILOT_SIZE,
    seed: int = SAMPLE_SEED,
) -> SampleResult:
    """Stratified draw: equal allocation across circuit x year cells, shortfalls refilled.

    One opinion per docket is kept (chosen at random with the seed) before the draw.
    """
    rng = random.Random(seed)
    excluded: Counter[str] = Counter()
    by_docket: dict[Any, list[dict[str, Any]]] = defaultdict(list)
    for rec in records:
        reason = exclusion_reason(rec)
        if reason:
            excluded[reason] += 1
            continue
        key = rec.get("docket_id") or ("opinion", rec.get("opinion_id"))
        by_docket[key].append(rec)

    pool: dict[tuple[str, int], list[dict[str, Any]]] = defaultdict(list)
    for key in sorted(by_docket, key=str):
        group = sorted(by_docket[key], key=lambda r: str(r.get("opinion_id")))
        keep = rng.choice(group)
        excluded["extra_opinion_same_docket"] += len(group) - 1
        pool[(circuit_for_district(keep["court_id"]), _year(keep))].append(keep)

    cells = [(c, y) for c in CIRCUITS for y in YEARS]
    for cell in cells:
        pool[cell].sort(key=lambda r: str(r.get("opinion_id")))
        rng.shuffle(pool[cell])

    base, extra = divmod(n, len(cells))
    extra_cells = set(rng.sample(cells, extra)) if extra else set()
    target = {cell: base + (1 if cell in extra_cells else 0) for cell in cells}
    take = {cell: min(target[cell], len(pool[cell])) for cell in cells}
    shortfall = {cell: target[cell] - take[cell] for cell in cells if take[cell] < target[cell]}

    remaining = n - sum(take.values())
    refilled: Counter[tuple[str, int]] = Counter()
    while remaining > 0:
        spare = [cell for cell in cells if take[cell] < len(pool[cell])]
        if not spare:
            break
        cell = rng.choice(spare)
        take[cell] += 1
        refilled[cell] += 1
        remaining -= 1

    sample: list[dict[str, Any]] = []
    for cell in cells:
        sample.extend(pool[cell][: take[cell]])

    def _cell(c: tuple[str, int]) -> str:
        return f"{c[0]}:{c[1]}"

    leave_out = {
        "seed": seed,
        "target_n": n,
        "drawn_n": len(sample),
        "unfilled": remaining,
        "excluded_by_reason": {r: excluded.get(r, 0) for r in REASONS},
        "eligible_by_cell": {_cell(c): len(pool[c]) for c in cells},
        "drawn_by_cell": {_cell(c): take[c] for c in cells},
        "shortfall_by_cell": {_cell(c): v for c, v in sorted(shortfall.items())},
        "refilled_by_cell": {_cell(c): v for c, v in sorted(refilled.items())},
        "eligible_not_drawn": sum(len(pool[c]) for c in cells) - len(sample),
    }
    return SampleResult(sample=sample, leave_out=leave_out)
