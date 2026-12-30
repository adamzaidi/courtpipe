"""Comparisons, audit gate, embedder guards, and the end-to-end report on synthetic data."""

from __future__ import annotations

import sys

import numpy as np
import pytest

from analysis.semantic.audit import draw_audit_rows, score_audit, write_audit_sheet
from analysis.semantic.compare import compare_factor, cramers_v
from analysis.semantic.embed import (
    MODEL_ID,
    LocalSentenceEmbedder,
    tfidf_vectors,
    weights_fingerprint,
)
from analysis.semantic.report import PrivacyError, assert_aggregate_only, run_track
from tests.semantic_synth import blobs, noise, unique_texts

PASSED_AUDIT = {"passage_gate_passed": True, "outcome_gate_passed": True}


def _records(y: np.ndarray) -> list[dict]:
    texts = unique_texts(y)
    circuits = ["ca2", "ca9", "ca5"]
    return [
        {
            "normalized": texts[i],
            "circuit": circuits[i % 3],
            "year": 2016 + i % 8,
            "outcome": ["granted", "denied", "granted_in_part", "unclear"][i % 4],
            "judge_ref": f"raw-judge-{i // 2}",
        }
        for i in range(len(y))
    ]


# Comparisons


def test_strong_association_is_above_null():
    labels = np.array([0] * 60 + [1] * 60)
    factor = ["ca2"] * 60 + ["ca9"] * 60
    keys = [f"k{i}" for i in range(120)]
    res = compare_factor(labels, factor, keys, 2, n_boot=200)
    assert res["cramers_v"] == pytest.approx(1.0)
    assert res["above_permutation_null"] is True
    g = {row["value"]: row for row in res["groups"]}
    assert g["ca2"]["share_by_cluster"] == [1.0, 0.0]
    assert g["ca2"]["ci95_by_cluster"][0] == [1.0, 1.0]


def test_no_association_is_not_above_null():
    rng = np.random.default_rng(0)
    labels = rng.integers(0, 3, size=300)
    factor = rng.choice(["ca1", "ca2", "ca3"], size=300)
    res = compare_factor(labels, factor, [f"k{i}" for i in range(300)], 3, n_boot=300)
    assert res["above_permutation_null"] is False
    assert res["cramers_v_ci95"] is not None


def test_small_groups_suppressed_and_excluded_values_dropped():
    labels = np.array([0, 1] * 30 + [0] * 5)
    factor = ["granted"] * 30 + ["denied"] * 30 + ["rare"] * 5
    res = compare_factor(labels, factor, [str(i) for i in range(65)], 2, n_boot=100)
    assert res["groups_suppressed_small_n"] == 1
    assert {g["value"] for g in res["groups"]} == {"granted", "denied"}
    res2 = compare_factor(labels, factor, [str(i) for i in range(65)], 2, n_boot=100, exclude=["denied"])
    assert {g["value"] for g in res2["groups"]} == {"granted"}


def test_cramers_v_degenerate():
    assert cramers_v([0, 0, 0], ["a", "b", "c"]) is None


# Audit gate


def _rows(correct: int, total: int = 50) -> list[dict]:
    return [
        {"passage_correct": "y" if i < correct else "n", "outcome_correct": "y"} for i in range(total)
    ]


def test_audit_gate_45_of_50():
    assert score_audit(_rows(45))["passage_gate_passed"]
    assert not score_audit(_rows(44))["passage_gate_passed"]


def test_audit_blank_counts_as_wrong_and_partial_sheet_fails():
    rows = _rows(50)
    for r in rows[:6]:
        r["passage_correct"] = ""
    assert not score_audit(rows)["passage_gate_passed"]
    assert not score_audit(_rows(49, total=49))["passage_gate_passed"]


def test_audit_sheet_only_under_data_semantic(tmp_path):
    rows = draw_audit_rows([{"opinion_id": i, "passage": "p"} for i in range(80)])
    assert len(rows) == 50
    assert rows == draw_audit_rows([{"opinion_id": i, "passage": "p"} for i in reversed(range(80))])
    with pytest.raises(ValueError):
        write_audit_sheet(rows, tmp_path / "audit.csv")
    out = write_audit_sheet(rows, tmp_path / "data/semantic/audit/sheet.csv")
    assert out.read_text().startswith("row,opinion_id")


# Embedder guards


def test_embed_module_does_not_import_model_library():
    assert "sentence_transformers" not in sys.modules
    assert MODEL_ID == "BAAI/bge-small-en-v1.5"


def test_embedder_refuses_without_pinned_revision(tmp_path):
    with pytest.raises(RuntimeError, match="not pinned"):
        LocalSentenceEmbedder(tmp_path, revision=None)


def test_embedder_refuses_missing_model_dir(tmp_path):
    with pytest.raises(FileNotFoundError):
        LocalSentenceEmbedder(tmp_path / "missing", revision="abc123")


def test_weights_fingerprint_is_deterministic(tmp_path):
    (tmp_path / "a.bin").write_bytes(b"x")
    (tmp_path / "b.json").write_text("{}")
    assert weights_fingerprint(tmp_path) == weights_fingerprint(tmp_path)


def test_tfidf_vectors_normalized():
    X = tfidf_vectors(unique_texts(np.repeat(np.arange(3), 10)), seed=1)
    assert X.shape[0] == 30
    assert np.allclose(np.linalg.norm(X, axis=1), 1.0)


# Privacy guard and end-to-end


def test_privacy_guard():
    with pytest.raises(PrivacyError):
        assert_aggregate_only({"groups": [{"judge_key": "abc"}]})
    with pytest.raises(PrivacyError):
        assert_aggregate_only({"note": "x" * 500})
    assert_aggregate_only({"groups": [{"value": "ca2", "n": 12}]})


def test_run_stops_when_audit_fails():
    X, y = blobs(10, 2)
    rep = run_track(_records(y), X, {"passage_gate_passed": False}, "stub", is_fixture=True)
    assert rep["stopped_at"] == "passage_audit"
    assert "primary" not in rep


def test_run_reports_no_stable_clusters_on_noise():
    X = noise(150, seed=4)
    rep = run_track(_records(np.zeros(150, dtype=int)), X, PASSED_AUDIT, "stub", is_fixture=True, n_boot=100)
    assert rep["result"] == "no_stable_clusters"
    assert rep["stopped_at"] == "seed_stability"
    assert "comparisons" not in rep
    assert_aggregate_only(rep)


def test_run_end_to_end_is_aggregate_only():
    X, y = blobs(40, 3)
    recs = _records(y)
    rep = run_track(recs, X, PASSED_AUDIT, "stub", leave_out={"drawn_n": 120}, is_fixture=True, n_boot=100)
    assert rep["fixture"] and "Not a result" in rep["note"]
    assert rep["result"] == "clusters_reported"
    assert rep["primary"]["k"] == 3 and rep["primary"]["stability"]["passed"]
    assert set(rep["comparisons"]) == {"circuit", "year", "outcome"}
    outcome_values = {g["value"] for g in rep["comparisons"]["outcome"]["groups"]}
    assert "unclear" not in outcome_values
    flat = repr(rep)
    assert "raw-judge" not in flat
    assert recs[0]["normalized"] not in flat
    assert_aggregate_only(rep)


def test_run_skips_outcome_when_outcome_tag_fails():
    X, y = blobs(40, 3)
    audit = {"passage_gate_passed": True, "outcome_gate_passed": False}
    rep = run_track(_records(y), X, audit, "stub", is_fixture=True, n_boot=100)
    assert rep["comparisons"]["outcome"] == {"skipped": "outcome_tag_failed_hand_check"}
