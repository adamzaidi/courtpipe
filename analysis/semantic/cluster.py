"""K-means clustering of passage vectors, k selection, and the five-seed stability check."""

from __future__ import annotations

from dataclasses import dataclass, asdict, field
from itertools import combinations
from typing import Any, Sequence

import numpy as np
from sklearn.cluster import KMeans
from sklearn.metrics import adjusted_rand_score, silhouette_score
from sklearn.preprocessing import normalize

PRIMARY_SEED = 20261230
STABILITY_SEEDS = (20261230, 20261231, 20261232, 20261233, 20261234)
K_RANGE = tuple(range(2, 9))
SUBSAMPLE_SHARE = 0.9

# Stability bar, set before any real data: across the 10 pairs of the 5 seed runs,
# mean adjusted Rand index >= 0.80 and the worst pair >= 0.70.
STABILITY_MEAN_ARI_MIN = 0.80
STABILITY_MIN_ARI_MIN = 0.70


def fit_kmeans(X: np.ndarray, k: int, seed: int, n_init: int = 10) -> KMeans:
    return KMeans(n_clusters=k, n_init=n_init, random_state=seed).fit(X)


def choose_k(X: np.ndarray, k_range: Sequence[int] = K_RANGE, seed: int = PRIMARY_SEED) -> dict[str, Any]:
    """Pick k with the highest silhouette among k_range. Ties go to the smaller k."""
    X = normalize(X)
    scores: dict[int, float] = {}
    for k in k_range:
        if k >= len(X):
            break
        labels = fit_kmeans(X, k, seed).labels_
        if len(set(labels)) < 2:
            continue
        scores[k] = float(silhouette_score(X, labels))
    if not scores:
        raise ValueError("too few passages to cluster")
    best = max(scores, key=lambda k: (round(scores[k], 6), -k))
    return {"k": best, "silhouette_by_k": scores}


def seed_run_labels(X: np.ndarray, k: int, seed: int, share: float = SUBSAMPLE_SHARE) -> np.ndarray:
    """One stability run: fit on a seeded subsample with one initialization, label all rows."""
    rng = np.random.default_rng(seed)
    n = len(X)
    m = max(k + 1, int(round(share * n)))
    idx = rng.choice(n, size=min(m, n), replace=False)
    model = fit_kmeans(X[idx], k, seed, n_init=1)
    return model.predict(X)


@dataclass
class StabilityResult:
    k: int
    seeds: tuple[int, ...]
    pairwise_ari: list[float] = field(default_factory=list)
    mean_ari: float = 0.0
    min_ari: float = 0.0
    passed: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def seed_stability(X: np.ndarray, k: int, seeds: Sequence[int] = STABILITY_SEEDS) -> StabilityResult:
    X = normalize(X)
    runs = [seed_run_labels(X, k, s) for s in seeds]
    aris = [float(adjusted_rand_score(a, b)) for a, b in combinations(runs, 2)]
    mean, low = float(np.mean(aris)), float(np.min(aris))
    return StabilityResult(
        k=k,
        seeds=tuple(seeds),
        pairwise_ari=[round(a, 4) for a in aris],
        mean_ari=round(mean, 4),
        min_ari=round(low, 4),
        passed=mean >= STABILITY_MEAN_ARI_MIN and low >= STABILITY_MIN_ARI_MIN,
    )


@dataclass
class Clustering:
    method: str
    k: int
    labels: np.ndarray
    silhouette_by_k: dict[int, float]
    stability: StabilityResult

    def summary(self) -> dict[str, Any]:
        sizes = np.bincount(self.labels, minlength=self.k).tolist()
        return {
            "method": self.method,
            "k": self.k,
            "cluster_sizes": sizes,
            "silhouette_by_k": {str(k): round(v, 4) for k, v in self.silhouette_by_k.items()},
            "stability": self.stability.to_dict(),
        }


def cluster_vectors(X: np.ndarray, method: str, seed: int = PRIMARY_SEED) -> Clustering:
    X = normalize(X)
    choice = choose_k(X, seed=seed)
    k = choice["k"]
    labels = fit_kmeans(X, k, seed).labels_
    return Clustering(
        method=method,
        k=k,
        labels=labels,
        silhouette_by_k=choice["silhouette_by_k"],
        stability=seed_stability(X, k),
    )
