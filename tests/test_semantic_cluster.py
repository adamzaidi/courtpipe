"""Clustering, seed stability, and confound checks on synthetic embeddings. No network."""

from __future__ import annotations

import numpy as np

from analysis.semantic.cluster import (
    STABILITY_MEAN_ARI_MIN,
    STABILITY_MIN_ARI_MIN,
    STABILITY_SEEDS,
    choose_k,
    cluster_vectors,
    seed_stability,
)
from analysis.semantic.confounds import (
    boilerplate_check,
    near_duplicate_groups,
    opaque_key,
    same_judge_check,
)
from tests.semantic_synth import blobs, noise, unique_texts


def test_thresholds_are_fixed():
    assert len(STABILITY_SEEDS) == 5
    assert STABILITY_MEAN_ARI_MIN == 0.80
    assert STABILITY_MIN_ARI_MIN == 0.70


def test_choose_k_recovers_separated_groups():
    X, _ = blobs(30, 3)
    assert choose_k(X)["k"] == 3


def test_separated_groups_are_stable():
    X, y = blobs(40, 3)
    res = cluster_vectors(X, "embedding")
    assert res.k == 3
    assert res.stability.passed
    assert len(res.stability.pairwise_ari) == 10


def test_noise_is_not_stable():
    X = noise(150, seed=3)
    res = seed_stability(X, 5)
    assert not res.passed


def test_near_duplicates_grouped():
    base = "to survive a motion to dismiss a complaint must contain sufficient factual matter accepted as true"
    texts = [base, base + " here", "an entirely different statement of the pleading rule in this court", base]
    g = near_duplicate_groups(texts)
    assert g[0] == g[1] == g[3]
    assert g[2] != g[0]


def test_boilerplate_check_passes_when_clusters_exist_without_copies():
    X, y = blobs(40, 3)
    groups = near_duplicate_groups(unique_texts(y))
    res = boilerplate_check(X, y, groups, 3)
    assert res["passed"] and res["status"] == "pass"
    assert res["boilerplate_share"] == 0


def test_boilerplate_check_fails_when_clusters_are_copies():
    rng = np.random.default_rng(1)
    centers = rng.normal(size=(3, 16)) * 3
    copies = np.vstack([centers[c] + rng.normal(scale=0.01, size=(30, 16)) for c in range(3)])
    singles = noise(120, seed=2)
    X = np.vstack([copies, singles])
    texts = [f"template {c} copied verbatim standard text for the pleading rule" for c in np.repeat(range(3), 30)]
    texts += unique_texts(np.zeros(120, dtype=int), seed=5)
    labels = np.concatenate([np.repeat(np.arange(3), 30), rng.integers(0, 3, size=120)])
    res = boilerplate_check(X, labels, near_duplicate_groups(texts), 3)
    assert not res["passed"]
    assert res["status"] == "boilerplate_driven"


def test_boilerplate_check_inconclusive_when_mostly_copies():
    X, y = blobs(20, 3)
    texts = [f"template {c} identical words in each copy of the standard" for c in y]
    res = boilerplate_check(X, y, near_duplicate_groups(texts), 3)
    assert res["status"] == "inconclusive" and not res["passed"]


def test_same_judge_check_passes_with_many_judges():
    X, y = blobs(40, 3)
    keys = [f"k{i // 2}" for i in range(len(y))]
    res = same_judge_check(X, y, keys, 3)
    assert res["passed"]
    assert res["clusters_with_one_group_over_half"] == 0


def test_same_judge_check_fails_with_few_judges():
    X, y = blobs(40, 3)
    keys = [f"k{c}" for c in y]
    res = same_judge_check(X, y, keys, 3)
    assert not res["passed"] and res["status"] == "inconclusive"


def test_same_judge_check_flags_a_dominated_cluster():
    X, y = blobs(40, 2)
    keys = ["solo" if (c == 0 and i % 40 < 30) else f"k{i}" for i, c in enumerate(y)]
    res = same_judge_check(X, y, keys, 2)
    assert res["clusters_with_one_group_over_half"] == 1
    assert not res["passed"]


def test_same_judge_output_has_no_keys():
    X, y = blobs(40, 3)
    keys = [f"k{i}" for i in range(len(y))]
    res = same_judge_check(X, y, keys, 3)
    assert "k1" not in repr(res)


def test_opaque_key_is_salted():
    assert opaque_key("judge-7", b"a") != opaque_key("judge-7", b"b")
    assert opaque_key("judge-7", b"a") == opaque_key("judge-7", b"a")
    assert opaque_key(None, b"a") is None
    assert "judge-7" not in opaque_key("judge-7", b"a")
