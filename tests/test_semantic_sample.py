"""Pilot draw and leave-out record on made-up candidates. No network."""

from __future__ import annotations

from analysis.semantic.sample import (
    CIRCUITS,
    YEARS,
    candidate_search_params,
    draw_pilot,
    exclusion_reason,
)

COURTS = {
    "ca1": "mad", "ca2": "nysd", "ca3": "paed", "ca4": "mdd", "ca5": "txsd", "ca6": "ohnd",
    "ca7": "ilnd", "ca8": "mnd", "ca9": "cand", "ca10": "cod", "ca11": "flsd", "cadc": "dcd",
}


def _rec(i: int, court: str, year: int, **kw) -> dict:
    base = {
        "opinion_id": i,
        "docket_id": 10_000 + i,
        "court_id": court,
        "date_filed": f"{year}-06-01",
        "plain_text": "made-up opinion text",
        "cites_plausibility": True,
        "rules_on_12b6": True,
    }
    base.update(kw)
    return base


def _pool(per_cell: int) -> list[dict]:
    out, i = [], 0
    for c in CIRCUITS:
        for y in YEARS:
            for _ in range(per_cell):
                out.append(_rec(i, COURTS[c], y))
                i += 1
    return out


def test_exclusion_reasons():
    assert exclusion_reason(_rec(1, "ca2", 2018)) == "not_district_court"
    assert exclusion_reason(_rec(1, "usdistct", 2018)) == "not_district_court"
    assert exclusion_reason(_rec(1, "nybk", 2018)) == "unknown_circuit"
    assert exclusion_reason(_rec(1, "nysd", 2015)) == "outside_years"
    assert exclusion_reason(_rec(1, "nysd", 2024)) == "outside_years"
    assert exclusion_reason(_rec(1, "nysd", 2018, plain_text="")) == "no_text"
    assert exclusion_reason(_rec(1, "nysd", 2018, cites_plausibility=False)) == "no_plausibility_cite"
    assert exclusion_reason(_rec(1, "nysd", 2018, rules_on_12b6=False)) == "not_12b6_ruling"
    assert exclusion_reason(_rec(1, "nysd", 2018)) is None


def test_full_pool_draws_300_balanced_and_reproducible():
    pool = _pool(5)
    a = draw_pilot(pool)
    b = draw_pilot(list(reversed(pool)))
    assert len(a.sample) == 300
    assert [r["opinion_id"] for r in a.sample] == [r["opinion_id"] for r in b.sample]
    counts = a.leave_out["drawn_by_cell"].values()
    assert min(counts) == 3 and max(counts) == 4
    assert a.leave_out["eligible_not_drawn"] == len(pool) - 300


def test_shortfall_is_recorded_and_refilled():
    pool = [r for r in _pool(5) if not (r["court_id"] == "dcd" and r["date_filed"].startswith("2016"))]
    res = draw_pilot(pool)
    assert len(res.sample) == 300
    assert res.leave_out["eligible_by_cell"]["cadc:2016"] == 0
    assert res.leave_out["shortfall_by_cell"]["cadc:2016"] >= 3
    assert sum(res.leave_out["refilled_by_cell"].values()) == res.leave_out["shortfall_by_cell"]["cadc:2016"]


def test_small_pool_records_unfilled():
    res = draw_pilot(_pool(1))
    assert len(res.sample) == 96
    assert res.leave_out["unfilled"] == 204


def test_one_opinion_per_docket_and_exclusions_counted():
    pool = _pool(5)
    pool.append(_rec(9001, "nysd", 2018, docket_id=10_000))
    pool.append(_rec(9002, "nysd", 2012))
    res = draw_pilot(pool)
    assert res.leave_out["excluded_by_reason"]["extra_opinion_same_docket"] == 1
    assert res.leave_out["excluded_by_reason"]["outside_years"] == 1
    dockets = [r["docket_id"] for r in res.sample]
    assert len(dockets) == len(set(dockets))


def test_leave_out_is_aggregate():
    res = draw_pilot(_pool(5))
    flat = repr(res.leave_out)
    assert "made-up opinion text" not in flat
    assert "opinion_id" not in flat and "docket_id" not in flat


def test_search_params_are_built_not_sent():
    p = candidate_search_params(2019)
    assert p["filed_after"] == "2019-01-01" and p["type"] == "o"
    assert "nysd" in p["court"]
