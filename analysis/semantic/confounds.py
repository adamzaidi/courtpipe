"""Checks that clusters are not only copied boilerplate or only the same judge.

The judge check takes an opaque grouping key. The key is made in memory with a
per-run secret salt and is never written out. Results are aggregate numbers only.
"""

from __future__ import annotations

import hashlib
import hmac
import re
from typing import Any, Sequence

import numpy as np
from sklearn.metrics import adjusted_rand_score
from sklearn.preprocessing import normalize

from analysis.semantic.cluster import STABILITY_SEEDS, fit_kmeans

SHINGLE_WORDS = 5
NEAR_DUPLICATE_JACCARD = 0.80
# A confound check passes when a refit without the confound reproduces the clusters
# at this adjusted Rand index. Same floor as the worst-pair stability bar.
CONFOUND_ARI_MIN = 0.70
MIN_SINGLETON_SHARE = 0.5
MIN_KEYS_PER_CLUSTER = 5
DOMINANT_KEY_SHARE = 0.5


def opaque_key(raw_id: Any, salt: bytes) -> str | None:
    if raw_id in (None, ""):
        return None
    return hmac.new(salt, str(raw_id).encode(), hashlib.sha256).hexdigest()[:16]


def shingles(text: str, n: int = SHINGLE_WORDS) -> set[tuple[str, ...]]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    if len(words) < n:
        return {tuple(words)} if words else set()
    return {tuple(words[i : i + n]) for i in range(len(words) - n + 1)}


def jaccard(a: set, b: set) -> float:
    if not a and not b:
        return 1.0
    return len(a & b) / len(a | b)


def near_duplicate_groups(texts: Sequence[str], threshold: float = NEAR_DUPLICATE_JACCARD) -> np.ndarray:
    """Group id per passage. Passages joined by any pair at or above the Jaccard threshold share a group."""
    sh = [shingles(t) for t in texts]
    parent = list(range(len(texts)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i in range(len(texts)):
        for j in range(i + 1, len(texts)):
            if jaccard(sh[i], sh[j]) >= threshold:
                parent[find(i)] = find(j)
    roots = [find(i) for i in range(len(texts))]
    remap = {r: g for g, r in enumerate(dict.fromkeys(roots))}
    return np.array([remap[r] for r in roots])


def boilerplate_flags(groups: np.ndarray) -> np.ndarray:
    counts = np.bincount(groups)
    return counts[groups] > 1


def boilerplate_check(X: np.ndarray, labels: np.ndarray, groups: np.ndarray, k: int) -> dict[str, Any]:
    """Do the clusters survive among passages that were not copied from another opinion?

    Refit k-means with the same k on singleton passages only (five seeds) and compare
    with the original labels on those passages.
    """
    X = normalize(X)
    flags = boilerplate_flags(groups)
    single = np.flatnonzero(~flags)
    share = float(len(single) / len(X))
    per_cluster = [
        round(float(flags[labels == c].mean()), 4) if (labels == c).any() else None for c in range(k)
    ]
    out: dict[str, Any] = {
        "boilerplate_share": round(1 - share, 4),
        "boilerplate_share_by_cluster": per_cluster,
        "near_duplicate_groups": int(len(set(groups[flags].tolist()))),
    }
    if share < MIN_SINGLETON_SHARE or len(single) <= k * MIN_KEYS_PER_CLUSTER:
        out.update(status="inconclusive", passed=False, reason="too_few_singleton_passages")
        return out
    aris = []
    for seed in STABILITY_SEEDS:
        refit = fit_kmeans(X[single], k, seed).labels_
        aris.append(float(adjusted_rand_score(labels[single], refit)))
    mean = float(np.mean(aris))
    out.update(
        singleton_refit_ari=[round(a, 4) for a in aris],
        mean_ari=round(mean, 4),
        passed=mean >= CONFOUND_ARI_MIN,
        status="pass" if mean >= CONFOUND_ARI_MIN else "boilerplate_driven",
    )
    return out


def same_judge_check(X: np.ndarray, labels: np.ndarray, keys: Sequence[str | None], k: int) -> dict[str, Any]:
    """Do the clusters survive when each judge contributes one passage?

    For each of five seeds, keep one passage per grouping key (rows with no key are kept
    as their own group), refit with the same k, and compare with the original labels.
    Only aggregate numbers are returned.
    """
    X = normalize(X)
    keys = [kk if kk else f"_row{i}" for i, kk in enumerate(keys)]
    uniq = sorted(set(keys))
    by_key: dict[str, list[int]] = {u: [] for u in uniq}
    for i, kk in enumerate(keys):
        by_key[kk].append(i)

    dominated = 0
    for c in range(k):
        members = [keys[i] for i in np.flatnonzero(labels == c)]
        if members:
            top = max(members.count(m) for m in set(members))
            dominated += int(top / len(members) > DOMINANT_KEY_SHARE)

    out: dict[str, Any] = {
        "distinct_groups": len(uniq),
        "clusters_with_one_group_over_half": dominated,
    }
    if len(uniq) < MIN_KEYS_PER_CLUSTER * k:
        out.update(status="inconclusive", passed=False, reason="too_few_distinct_groups")
        return out
    aris = []
    for seed in STABILITY_SEEDS:
        rng = np.random.default_rng(seed)
        idx = np.array([rng.choice(by_key[u]) for u in uniq])
        refit = fit_kmeans(X[idx], k, seed).labels_
        aris.append(float(adjusted_rand_score(labels[idx], refit)))
    mean = float(np.mean(aris))
    passed = mean >= CONFOUND_ARI_MIN and dominated == 0
    out.update(
        one_per_group_refit_ari=[round(a, 4) for a in aris],
        mean_ari=round(mean, 4),
        passed=passed,
        status="pass" if passed else "judge_driven",
    )
    return out
