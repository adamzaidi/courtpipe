"""Synthetic passages and embeddings for the semantic-track tests. Nothing here is real data."""

from __future__ import annotations

import numpy as np

DIM = 16


def blobs(n_per: int, k: int, seed: int = 0, spread: float = 0.05) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    centers = rng.normal(size=(k, DIM)) * 3
    X = np.vstack([centers[c] + rng.normal(scale=spread, size=(n_per, DIM)) for c in range(k)])
    y = np.repeat(np.arange(k), n_per)
    return X, y


def noise(n: int, seed: int = 0) -> np.ndarray:
    return np.random.default_rng(seed).normal(size=(n, DIM))


def unique_texts(labels: np.ndarray, seed: int = 0) -> list[str]:
    """Distinct made-up passages; passages in the same synthetic group share some wording."""
    rng = np.random.default_rng(seed)
    out = []
    for i, c in enumerate(labels):
        filler = " ".join(f"w{int(x)}" for x in rng.integers(0, 5000, size=12))
        out.append(f"variant{c} phrase{c} standard wording{c} passage{i} {filler}")
    return out
