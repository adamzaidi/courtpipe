"""Cluster shares by circuit, year, and outcome, with 95% bootstrap intervals.

Associations only. Rows are resampled by the opaque grouping key so that several
opinions by one judge move together. Groups below MIN_GROUP_N are suppressed.
"""

from __future__ import annotations

from typing import Any, Sequence

import numpy as np

BOOTSTRAP_SEED = 20261230
N_BOOT = 2000
MIN_GROUP_N = 10
FACTORS = ("circuit", "year", "outcome")


def cramers_v(a: Sequence[Any], b: Sequence[Any]) -> float | None:
    a_vals, a_idx = np.unique(np.asarray(a, dtype=str), return_inverse=True)
    b_vals, b_idx = np.unique(np.asarray(b, dtype=str), return_inverse=True)
    r, c = len(a_vals), len(b_vals)
    if r < 2 or c < 2:
        return None
    table = np.zeros((r, c))
    np.add.at(table, (a_idx, b_idx), 1)
    n = table.sum()
    expected = table.sum(1, keepdims=True) * table.sum(0, keepdims=True) / n
    chi2 = float(((table - expected) ** 2 / np.where(expected == 0, 1, expected)).sum())
    return float(np.sqrt(chi2 / (n * (min(r, c) - 1))))


def _boot_indices(boot_keys: Sequence[str], rng: np.random.Generator, n_boot: int):
    keys = np.asarray(boot_keys, dtype=str)
    uniq, inv = np.unique(keys, return_inverse=True)
    members = [np.flatnonzero(inv == g) for g in range(len(uniq))]
    for _ in range(n_boot):
        pick = rng.integers(0, len(uniq), size=len(uniq))
        yield np.concatenate([members[g] for g in pick])


def _interval(values: list[float]) -> list[float] | None:
    vals = [v for v in values if v is not None and not np.isnan(v)]
    if len(vals) < 50:
        return None
    lo, hi = np.percentile(vals, [2.5, 97.5])
    return [round(float(lo), 4), round(float(hi), 4)]


def compare_factor(
    labels: Sequence[int],
    factor: Sequence[Any],
    boot_keys: Sequence[str],
    k: int,
    n_boot: int = N_BOOT,
    seed: int = BOOTSTRAP_SEED,
    min_group_n: int = MIN_GROUP_N,
    exclude: Sequence[Any] = (),
) -> dict[str, Any]:
    labels = np.asarray(labels)
    factor = np.asarray([str(f) for f in factor])
    boot_keys = np.asarray(boot_keys, dtype=str)
    keep = ~np.isin(factor, [str(e) for e in exclude])
    labels, factor, boot_keys = labels[keep], factor[keep], boot_keys[keep]

    values, counts = np.unique(factor, return_counts=True)
    shown = [v for v, n in zip(values, counts) if n >= min_group_n]
    suppressed = int(sum(1 for n in counts if n < min_group_n))
    mask = np.isin(factor, shown)
    labels, factor, boot_keys = labels[mask], factor[mask], boot_keys[mask]

    rng = np.random.default_rng(seed)
    boot_share: dict[str, list[list[float]]] = {v: [[] for _ in range(k)] for v in shown}
    boot_v: list[float] = []
    for idx in _boot_indices(boot_keys, rng, n_boot) if len(labels) else []:
        lb, fb = labels[idx], factor[idx]
        v = cramers_v(lb, fb)
        if v is not None:
            boot_v.append(v)
        for g in shown:
            sel = lb[fb == g]
            for c in range(k):
                boot_share[g][c].append(float((sel == c).mean()) if len(sel) else np.nan)

    groups = []
    for g in shown:
        sel = labels[factor == g]
        groups.append(
            {
                "value": g,
                "n": int(len(sel)),
                "share_by_cluster": [round(float((sel == c).mean()), 4) for c in range(k)],
                "ci95_by_cluster": [_interval(boot_share[g][c]) for c in range(k)],
            }
        )
    v = cramers_v(labels, factor) if len(labels) else None
    null_v: list[float] = []
    for _ in range(n_boot if len(labels) else 0):
        pv = cramers_v(labels, rng.permutation(factor))
        if pv is not None:
            null_v.append(pv)
    null95 = round(float(np.percentile(null_v, 95)), 4) if len(null_v) >= 50 else None
    return {
        "n": int(len(labels)),
        "groups": groups,
        "groups_suppressed_small_n": suppressed,
        "rows_excluded": int((~keep).sum()) + int((~mask).sum()),
        "cramers_v": None if v is None else round(v, 4),
        "cramers_v_ci95": _interval(boot_v),
        "cramers_v_permutation_null95": null95,
        "above_permutation_null": None if v is None or null95 is None else v > null95,
        "n_boot": n_boot,
        "seed": seed,
    }
