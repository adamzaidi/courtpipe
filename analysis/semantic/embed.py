"""Passage vectors: the pinned local embedding model, and the TF-IDF baseline.

The embedding model is loaded only from a local directory with the Hugging Face hub
forced offline. This module never downloads weights. `sentence-transformers` is in the
optional `semantic` extra, so it is imported lazily.
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Protocol, Sequence

import numpy as np
from sklearn.decomposition import TruncatedSVD
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.preprocessing import normalize

MODEL_ID = "BAAI/bge-small-en-v1.5"
# Hugging Face commit hash of MODEL_ID. Set once, when Adam first places the weights
# locally, and committed before any real passage is embedded. The embedder refuses to
# run while this is None.
MODEL_REVISION: str | None = None
LIBRARY_PIN = "sentence-transformers==3.0.1"
EMBED_DIM = 384
MAX_SEQ_TOKENS = 512

TFIDF_SVD_DIM = 100


class Embedder(Protocol):
    name: str

    def encode(self, texts: Sequence[str]) -> np.ndarray: ...


def weights_fingerprint(model_dir: str | Path) -> str:
    """SHA-256 over every file in the local model directory, in sorted path order."""
    root = Path(model_dir)
    h = hashlib.sha256()
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        h.update(str(path.relative_to(root)).encode())
        h.update(path.read_bytes())
    return h.hexdigest()


class LocalSentenceEmbedder:
    """MODEL_ID at MODEL_REVISION, loaded from `model_dir` with no network access."""

    def __init__(self, model_dir: str | Path, revision: str | None = MODEL_REVISION):
        if not revision:
            raise RuntimeError(
                "MODEL_REVISION is not pinned. Record the Hugging Face commit hash in "
                "analysis/semantic/embed.py before embedding real passages."
            )
        model_dir = Path(model_dir)
        if not model_dir.is_dir():
            raise FileNotFoundError(f"model directory not found: {model_dir}")
        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["TRANSFORMERS_OFFLINE"] = "1"
        from sentence_transformers import SentenceTransformer  # optional extra

        self.revision = revision
        self.fingerprint = weights_fingerprint(model_dir)
        self._model = SentenceTransformer(str(model_dir), device="cpu")
        self._model.max_seq_length = MAX_SEQ_TOKENS
        self.name = f"{MODEL_ID}@{revision}"

    def encode(self, texts: Sequence[str]) -> np.ndarray:
        vecs = self._model.encode(
            list(texts), batch_size=16, normalize_embeddings=True, show_progress_bar=False
        )
        return np.asarray(vecs, dtype=np.float64)

    def truncated_count(self, texts: Sequence[str]) -> int:
        tok = self._model.tokenizer
        return sum(1 for t in texts if len(tok(t)["input_ids"]) > MAX_SEQ_TOKENS)


def tfidf_vectors(texts: Sequence[str], seed: int, svd_dim: int = TFIDF_SVD_DIM) -> np.ndarray:
    """Baseline: word 1-2 gram TF-IDF, reduced with truncated SVD, then L2-normalized."""
    vec = TfidfVectorizer(ngram_range=(1, 2), min_df=2, sublinear_tf=True, lowercase=True)
    try:
        X = vec.fit_transform(texts)
    except ValueError:
        vec = TfidfVectorizer(ngram_range=(1, 2), min_df=1, sublinear_tf=True, lowercase=True)
        X = vec.fit_transform(texts)
    dim = min(svd_dim, X.shape[1] - 1, X.shape[0] - 1)
    if dim < 2:
        return normalize(X.toarray())
    Z = TruncatedSVD(n_components=dim, random_state=seed).fit_transform(X)
    return normalize(Z)
