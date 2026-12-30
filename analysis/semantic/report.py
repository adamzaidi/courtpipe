"""Run the checks in the order fixed by docs/semantic/SPEC.md and build an aggregate report.

The report may hold counts, shares, intervals, and corpus-level terms. It may not hold
passage text, opinion or docket ids, judge identities, or grouping keys.
`assert_aggregate_only` enforces that before anything is returned.
"""

from __future__ import annotations

import secrets
from typing import Any, Sequence

import numpy as np
from sklearn.feature_extraction.text import CountVectorizer
from sklearn.metrics import adjusted_rand_score

from analysis.semantic.cluster import PRIMARY_SEED, cluster_vectors
from analysis.semantic.compare import N_BOOT, compare_factor
from analysis.semantic.confounds import (
    boilerplate_check,
    near_duplicate_groups,
    opaque_key,
    same_judge_check,
)
from analysis.semantic.embed import tfidf_vectors

FORBIDDEN_KEYS = {
    "judge",
    "judge_id",
    "judge_name",
    "judge_key",
    "judge_ref",
    "assigned_to",
    "assigned_to_id",
    "author",
    "author_str",
    "docket_id",
    "opinion_id",
    "case_name",
    "passage",
    "text",
    "plain_text",
    "normalized",
    "token",
    "api_key",
}
MAX_STRING_LEN = 200
TERMS_PER_CLUSTER = 10
TERM_MIN_OPINIONS = 5
TERM_MIN_GROUPS = 3
OUTCOME_EXCLUDE = ("not_merits", "unclear")


class PrivacyError(ValueError):
    pass


def assert_aggregate_only(obj: Any, path: str = "report") -> None:
    if isinstance(obj, dict):
        for key, val in obj.items():
            if str(key).lower() in FORBIDDEN_KEYS:
                raise PrivacyError(f"forbidden key {path}.{key}")
            assert_aggregate_only(val, f"{path}.{key}")
    elif isinstance(obj, (list, tuple)):
        for i, val in enumerate(obj):
            assert_aggregate_only(val, f"{path}[{i}]")
    elif isinstance(obj, str) and len(obj) > MAX_STRING_LEN:
        raise PrivacyError(f"string longer than {MAX_STRING_LEN} chars at {path}")


def cluster_terms(texts: Sequence[str], labels: np.ndarray, keys: Sequence[str], k: int) -> list[list[str]]:
    """Top terms by share-in-cluster minus share-overall, limited to terms used in at least
    TERM_MIN_OPINIONS opinions by at least TERM_MIN_GROUPS distinct grouping keys."""
    vec = CountVectorizer(ngram_range=(1, 3), binary=True, min_df=min(TERM_MIN_OPINIONS, len(texts)))
    try:
        X = vec.fit_transform(texts).tocsc()
    except ValueError:
        return [[] for _ in range(k)]
    vocab = np.array(vec.get_feature_names_out())
    keys_arr = np.asarray(keys, dtype=str)
    allowed = np.array([len(set(keys_arr[X[:, j].indices])) >= TERM_MIN_GROUPS for j in range(X.shape[1])])
    overall = np.asarray(X.mean(axis=0)).ravel()
    out = []
    for c in range(k):
        sel = labels == c
        if not sel.any():
            out.append([])
            continue
        lift = np.asarray(X[sel].mean(axis=0)).ravel() - overall
        lift[~allowed] = -np.inf
        order = [j for j in np.argsort(-lift) if np.isfinite(lift[j]) and lift[j] > 0][:TERMS_PER_CLUSTER]
        out.append(vocab[order].tolist())
    return out


def run_track(
    records: Sequence[dict[str, Any]],
    embeddings: np.ndarray,
    audit: dict[str, Any],
    embedder_name: str,
    leave_out: dict[str, Any] | None = None,
    is_fixture: bool = False,
    n_boot: int = N_BOOT,
    embedder_meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """`records` are sampled opinions with a found passage, aligned with `embeddings` rows.

    Each record needs `normalized`, `circuit`, `year`, `outcome`, and `judge_ref` (raw id,
    may be None). `judge_ref` is hashed with a salt that exists only inside this call.
    """
    report: dict[str, Any] = {
        "track": "semantic_plausibility",
        "kind": "descriptive",
        "fixture": is_fixture,
        "note": "FIXTURE OUTPUT. Not a result." if is_fixture else "Associations only. Not causal.",
        "embedder": embedder_name,
        "embedder_meta": embedder_meta or {},
        "sample_leave_out": leave_out or {},
        "audit": {k: v for k, v in audit.items()},
    }
    if not audit.get("passage_gate_passed"):
        report.update(stopped_at="passage_audit", result="extractor_failed_hand_check")
        assert_aggregate_only(report)
        return report
    if len(records) != len(embeddings):
        raise ValueError("records and embeddings are not aligned")

    salt = secrets.token_bytes(32)
    keys = [opaque_key(r.get("judge_ref"), salt) or f"_row{i}" for i, r in enumerate(records)]
    del salt
    texts = [r["normalized"] for r in records]

    primary = cluster_vectors(np.asarray(embeddings, dtype=float), "embedding", seed=PRIMARY_SEED)
    baseline = cluster_vectors(tfidf_vectors(texts, seed=PRIMARY_SEED), "tfidf", seed=PRIMARY_SEED)
    report["n_passages"] = len(records)
    report["primary"] = primary.summary()
    report["baseline"] = baseline.summary()
    report["primary_vs_baseline_ari"] = round(float(adjusted_rand_score(primary.labels, baseline.labels)), 4)

    if not primary.stability.passed:
        report.update(stopped_at="seed_stability", result="no_stable_clusters")
        assert_aggregate_only(report)
        return report

    groups = near_duplicate_groups(texts)
    report["boilerplate_check"] = boilerplate_check(embeddings, primary.labels, groups, primary.k)
    report["same_judge_check"] = same_judge_check(embeddings, primary.labels, keys, primary.k)
    report["cluster_terms"] = cluster_terms(texts, primary.labels, keys, primary.k)

    comparisons = {
        "circuit": compare_factor(primary.labels, [r["circuit"] for r in records], keys, primary.k, n_boot=n_boot),
        "year": compare_factor(primary.labels, [r["year"] for r in records], keys, primary.k, n_boot=n_boot),
    }
    if audit.get("outcome_gate_passed"):
        comparisons["outcome"] = compare_factor(
            primary.labels, [r["outcome"] for r in records], keys, primary.k, n_boot=n_boot, exclude=OUTCOME_EXCLUDE
        )
    else:
        comparisons["outcome"] = {"skipped": "outcome_tag_failed_hand_check"}
    report["comparisons"] = comparisons

    limits = []
    if not report["boilerplate_check"].get("passed"):
        limits.append("clusters may reflect copied boilerplate: " + report["boilerplate_check"]["status"])
    if not report["same_judge_check"].get("passed"):
        limits.append("clusters may reflect the same judge: " + report["same_judge_check"]["status"])
    if report["primary_vs_baseline_ari"] >= 0.80:
        limits.append("embedding clusters largely match the TF-IDF baseline (word overlap)")
    report["interpretation_limits"] = limits
    report["result"] = "clusters_reported"
    assert_aggregate_only(report)
    return report
