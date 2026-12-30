"""Ruling text read by analysis/semantic/ must never reach a prediction track."""

from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

PREDICTION_PATHS = (
    "analysis/mtd",
    "analysis/appeal",
    "analysis/model.py",
    "analysis/pred_metrics.py",
    "analysis/district_circuit.py",
    "analysis/cl_client.py",
    "analysis/cl_auth.py",
    "etl",
    "kaggle",
)


def _prediction_files() -> list[Path]:
    files: list[Path] = sorted(ROOT.glob("analysis/idb_*.py"))
    for rel in PREDICTION_PATHS:
        p = ROOT / rel
        files.extend(sorted(p.rglob("*.py")) if p.is_dir() else [p] if p.exists() else [])
    return files


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(), filename=str(path))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            names.add(mod)
            names.update(f"{mod}.{a.name}" for a in node.names)
    return names


def test_prediction_files_found():
    files = _prediction_files()
    rels = {f.relative_to(ROOT).as_posix() for f in files}
    assert "analysis/mtd/features.py" in rels
    assert "analysis/appeal/features.py" in rels
    assert "analysis/idb_evaluate.py" in rels


def test_prediction_tracks_do_not_import_semantic():
    offenders = []
    for path in _prediction_files():
        for name in _imports(path):
            if name == "analysis.semantic" or name.startswith("analysis.semantic."):
                offenders.append(f"{path.relative_to(ROOT)}: {name}")
        text = path.read_text()
        if "analysis.semantic" in text or "analysis/semantic" in text:
            offenders.append(f"{path.relative_to(ROOT)}: mentions analysis.semantic")
    assert not offenders, offenders


def test_semantic_does_not_import_prediction_tracks():
    """Keeps the dependency one-way: shared helpers only."""
    allowed = {"analysis.district_circuit", "analysis.pred_metrics"}
    for path in sorted((ROOT / "analysis/semantic").glob("*.py")):
        for name in _imports(path):
            if name.startswith("analysis.") and not name.startswith("analysis.semantic"):
                base = ".".join(name.split(".")[:2])
                assert base in allowed, f"{path.name} imports {name}"
