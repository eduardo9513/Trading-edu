"""
Reinforced memory module for trading strategies.

This module implements a simple yet powerful external memory inspired by
recent research into runtime‑learning and reinforcement learning based
experience replay.  Each memory item stores an intent, a record of the
experience and a utility value.  When retrieving memories the system
first filters by semantic similarity of the intent and then uses the
utility values to prioritise the most useful experiences.  After a
trade closes the utility of the memories involved is updated using a
reinforcement signal (the realised PnL).  This mechanism allows the
trader to gradually favour patterns that historically produced good
results and down‑weight those that produced poor outcomes.

The design here is largely based on the MemRL article referenced in
our project documentation, which describes a two‑phase retrieval
pipeline: similarity followed by value‑aware selection【157545773501523†L140-L146】.
Each memory item contains an intent, an experience dictionary and a
utility value【157545773501523†L123-L131】.  The memory supports storing new
experiences, retrieving the top‑k similar items and updating their
utility values.

Dependencies are optional: if `sentence_transformers` and `faiss` are
installed the memory will use a transformer model for embeddings and a
FAISS index for fast similarity search.  Otherwise a TF‑IDF fallback
from scikit‑learn is used.
"""

from __future__ import annotations

import os
import pickle
from dataclasses import dataclass, field
from typing import Any, Dict, List

import numpy as np  # type: ignore

try:
    from sentence_transformers import SentenceTransformer  # type: ignore
    import faiss  # type: ignore
except Exception:  # pragma: no cover - optional dependencies
    SentenceTransformer = None  # type: ignore
    faiss = None  # type: ignore

from sklearn.feature_extraction.text import TfidfVectorizer  # type: ignore
from sklearn.metrics.pairwise import cosine_similarity  # type: ignore


@dataclass
class MemoryItem:
    """Represents a single memory with its embedding and utility."""

    intent: str
    experience: Dict[str, Any]
    utility: float = 0.0
    embedding: np.ndarray = field(default_factory=lambda: np.zeros(1))


class BaseMemory:
    """Base class providing embedding and retrieval functionality."""

    def __init__(self, embedding_model: str | None = None) -> None:
        self.embedding_model_name = embedding_model
        self.items: List[MemoryItem] = []
        self._init_encoder()

    def _init_encoder(self) -> None:
        """Initialises the embedding encoder.  Uses a transformer model
        when available, otherwise falls back to TF‑IDF."""
        if SentenceTransformer is not None and self.embedding_model_name:
            self.encoder = SentenceTransformer(self.embedding_model_name)
        else:
            # Fallback: TF‑IDF vectoriser
            self.encoder = TfidfVectorizer()

    def _encode(self, texts: List[str]) -> np.ndarray:
        """Returns embeddings for a list of texts."""
        if SentenceTransformer is not None and isinstance(self.encoder, SentenceTransformer):
            embeddings = self.encoder.encode(texts, show_progress_bar=False)
        else:
            # If vocabulary is not fitted yet fit on the corpus itself
            if not hasattr(self.encoder, "vocabulary_"):
                self.encoder.fit(texts)
            embeddings = self.encoder.transform(texts).toarray()
        return np.array(embeddings)

    def store(self, intent: str, experience: Dict[str, Any], utility: float = 0.0) -> None:
        """Stores a new memory item."""
        embedding = self._encode([intent])[0]
        self.items.append(MemoryItem(intent=intent, experience=experience, utility=utility, embedding=embedding))

    def retrieve(self, query: str, k: int = 5) -> List[MemoryItem]:
        """Retrieves the top‐k memories most similar to the query by cosine
        similarity.  This base implementation does not take utility into
        account; subclasses may override this behaviour."""
        if not self.items:
            return []
        query_vec = self._encode([query])[0]
        embeddings = np.array([item.embedding for item in self.items])
        if embeddings.ndim == 1:
            embeddings = embeddings.reshape(-1, 1)
        sims = cosine_similarity([query_vec], embeddings)[0]
        idxs = sims.argsort()[::-1][:k]
        return [self.items[i] for i in idxs]


class ReinforcedMemory(BaseMemory):
    """Memory that combines similarity with utility for retrieval and
    updates utility based on observed rewards.

    The retrieval mechanism first selects 2*k memories using semantic
    similarity.  These candidates are then re‑ranked by a weighted
    combination of similarity and a normalised utility value【157545773501523†L140-L146】.
    The `utility_weight` parameter controls how much influence the utility
    has relative to similarity (0.0 = pure similarity; 1.0 = pure
    utility).  After retrieving memories and observing the reward of
    taking a decision, call `update_utility` with the selected items and
    the reward to adjust their utility values.  The update rule is a
    simple exponential moving average with learning rate
    `learning_rate`【157545773501523†L123-L136】.
    """

    def __init__(
        self,
        embedding_model: str | None = None,
        utility_weight: float = 0.5,
        learning_rate: float = 0.1,
        index_path: str | None = None,
    ) -> None:
        super().__init__(embedding_model)
        self.utility_weight = utility_weight
        self.learning_rate = learning_rate
        self.index_path = index_path or "reinforced_memory.pkl"
        self._faiss_index = None
        if faiss is not None:
            self._build_faiss_index()

    def _build_faiss_index(self) -> None:
        """Builds a FAISS index for fast similarity search if available."""
        if not self.items:
            return
        dimension = len(self.items[0].embedding)
        self._faiss_index = faiss.IndexFlatIP(dimension)
        embeddings = np.array([item.embedding for item in self.items]).astype("float32")
        if embeddings.ndim == 1:
            embeddings = embeddings.reshape(-1, 1)
        norms = np.linalg.norm(embeddings, axis=1, keepdims=True) + 1e-9
        normalised = embeddings / norms
        self._faiss_index.add(normalised)

    def store(self, intent: str, experience: Dict[str, Any], utility: float = 0.0) -> None:
        """Stores an item and updates the FAISS index if in use."""
        super().store(intent, experience, utility)
        if faiss is not None:
            item = self.items[-1]
            emb = item.embedding.astype("float32")
            norm = np.linalg.norm(emb) + 1e-9
            normalised = (emb / norm).reshape(1, -1)
            if self._faiss_index is None:
                dimension = normalised.shape[1]
                self._faiss_index = faiss.IndexFlatIP(dimension)
            self._faiss_index.add(normalised)

    def retrieve(self, query: str, k: int = 5) -> List[MemoryItem]:
        """Retrieves the most relevant memories using similarity and utility.

        If a FAISS index is present it is used for efficient search.
        Otherwise a cosine similarity is computed using scikit‑learn.
        After selecting 2*k candidates by similarity, the final k items
        are chosen by combining similarity and utility according to
        `utility_weight`【157545773501523†L140-L146】.
        """
        if not self.items:
            return []
        query_vec = self._encode([query])[0]
        query_norm = np.linalg.norm(query_vec) + 1e-9
        query_vec_norm = query_vec / query_norm
        # Retrieve candidates by similarity
        if faiss is not None and self._faiss_index is not None:
            q = query_vec_norm.astype("float32").reshape(1, -1)
            dists, idxs = self._faiss_index.search(q, k * 2)
            sims = dists[0]
            idxs = idxs[0]
        else:
            embeddings = np.array([item.embedding for item in self.items])
            if embeddings.ndim == 1:
                embeddings = embeddings.reshape(-1, 1)
            sims = cosine_similarity([query_vec_norm], embeddings)[0]
            idxs = sims.argsort()[::-1][: k * 2]
        # Normalise utilities
        utilities = np.array([self.items[i].utility for i in idxs])
        # El método ndarray.ptp() fue eliminado en NumPy 2.0.  Usamos np.ptp
        # en su lugar para calcular el rango (máx - mín) de los valores.
        util_range = np.ptp(utilities)
        if util_range > 0:
            norm_utils = (utilities - utilities.min()) / util_range
        else:
            norm_utils = np.zeros_like(utilities)
        # Combine similarity and utility
        scores = (1 - self.utility_weight) * sims[: len(idxs)] + self.utility_weight * norm_utils
        ranked = np.argsort(scores)[::-1][:k]
        selected = [self.items[idxs[i]] for i in ranked]
        return selected

    def update_utility(self, selected_items: List[MemoryItem], reward: float) -> None:
        """Updates the utility of selected memories using a reinforcement rule.

        For each memory in `selected_items`, the new utility is computed
        using an exponential moving average towards the received reward:

            new_utility = old_utility + learning_rate * (reward - old_utility)

        A positive reward increases the utility, while a negative reward
        decreases it【157545773501523†L123-L136】.  After updating utilities you
        should call `save()` to persist the state.
        """
        for item in selected_items:
            item.utility += self.learning_rate * (reward - item.utility)

    def save(self, path: str | None = None) -> None:
        """Saves the memory to disk using pickle."""
        path = path or self.index_path
        with open(path, "wb") as f:
            pickle.dump(self.items, f)

    def load(self, path: str | None = None) -> None:
        """Loads memory items from disk.  Rebuilds the FAISS index if
        applicable."""
        path = path or self.index_path
        if os.path.exists(path):
            with open(path, "rb") as f:
                items = pickle.load(f)
            if isinstance(items, list):
                self.items = items
            if faiss is not None:
                self._build_faiss_index()