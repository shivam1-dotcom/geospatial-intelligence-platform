"""Hybrid local retrieval. Neither the text nor vector-store payload is executable."""

from dataclasses import asdict, dataclass
from typing import Any, Literal

import numpy as np
from scipy.sparse import hstack
from sklearn.decomposition import TruncatedSVD
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.preprocessing import normalize
from threadpoolctl import threadpool_limits

from geomind.copilot.contracts import Context, Intent
from geomind.copilot.documents import LIBRARY, Passage, corpus
from geomind.io import fingerprint

Store = Literal["numpy", "qdrant"]
APPROVED = {p.key: p for p in LIBRARY}
DIMS = 64
SEED = 42


@dataclass(frozen=True)
class Hit:
    item: Passage
    score: float

    def describe(self) -> dict:
        return {
            "key": self.item.key,
            "title": self.item.title,
            "excerpt": self.item.text,
            "url": self.item.document,
            "similarity": round(self.score, 5),
            "zone_id": self.item.zone_id,
            "kind": "place" if self.item.zone_id else "method",
        }


class Retriever:
    def __init__(
        self, zones: list[dict], store: Store = "numpy", entries: tuple[Passage, ...] | None = None
    ):
        if store not in ("numpy", "qdrant"):
            raise ValueError("Unknown local vector store")
        self.store = store
        trusted = corpus(zones)
        self.registry = {p.key: p for p in trusted}
        candidates = entries if entries is not None else trusted
        self.docs = tuple(p for p in candidates if self.registry.get(p.key) == p)
        if len(self.docs) < 3 or len({p.key for p in self.docs}) != len(self.docs):
            raise ValueError("Retrieval needs at least three uniquely identified passages")
        self.version = fingerprint(
            {
                "entries": [asdict(x) for x in self.docs],
                "algorithm": "word-char-lsa-v1",
                "dimensions": DIMS,
                "seed": SEED,
            }
        )
        documents = [f"{p.title} {p.keywords} {p.text}" for p in self.docs]
        self.word = TfidfVectorizer(
            strip_accents="unicode",
            ngram_range=(1, 2),
            sublinear_tf=True,
            stop_words="english",
            dtype=np.float32,
        )
        self.char = TfidfVectorizer(
            strip_accents="unicode",
            analyzer="char_wb",
            ngram_range=(3, 5),
            sublinear_tf=True,
            dtype=np.float32,
        )
        self.lexical = normalize(
            hstack(
                [self.word.fit_transform(documents), self.char.fit_transform(documents) * 0.65],
                format="csr",
            )
        )
        components = min(DIMS, len(self.docs) - 1, self.lexical.shape[1] - 1)
        self.projector = TruncatedSVD(n_components=components, n_iter=6, random_state=SEED)
        with threadpool_limits(limits=1, user_api="blas"):
            self.embeddings = normalize(self.projector.fit_transform(self.lexical))
        if not np.isfinite(self.embeddings).all():
            raise ValueError("The embedding fit was invalid")
        self.client: Any = None
        if self.store == "qdrant":
            from qdrant_client import QdrantClient, models

            self.client = QdrantClient(":memory:")
            self.client.create_collection(
                "geomind",
                vectors_config=models.VectorParams(
                    size=components, distance=models.Distance.COSINE
                ),
            )
            self.client.upsert(
                "geomind",
                points=[
                    models.PointStruct(id=i, vector=v.tolist())
                    for i, v in enumerate(self.embeddings)
                ],
                wait=True,
            )

    def close(self) -> None:
        if self.client is not None:
            self.client.close()

    def info(self) -> dict:
        return dict(
            store=self.store,
            index=self.version,
            passages=len(self.docs),
            dimensions=self.embeddings.shape[1],
            embedding="TF-IDF + latent semantic analysis",
            seed=SEED,
        )

    def rank(self, text: str) -> list[Hit]:
        """Combine lexical and semantic similarity. External payloads are never requested."""
        query = normalize(
            hstack([self.word.transform([text]), self.char.transform([text]) * 0.65], format="csr")
        )
        lexical = (self.lexical @ query.T).toarray().ravel()
        vector = normalize(self.projector.transform(query))[0]
        if self.client is None:
            semantic = self.embeddings @ vector
        else:
            semantic = np.zeros(len(self.docs), dtype=np.float32)
            response = self.client.query_points(
                "geomind",
                query=vector.tolist(),
                limit=len(self.docs),
                with_payload=False,
                with_vectors=False,
            )
            for point in response.points:
                if (
                    type(point.id) is int
                    and 0 <= point.id < len(semantic)
                    and np.isfinite(point.score)
                ):
                    semantic[point.id] = np.clip(point.score, -1, 1)
        scores = 0.65 * lexical + 0.35 * semantic
        ordered = np.argsort(-np.round(scores, 6), kind="stable")
        # Pin content, labels and destinations. An altered chunk cannot inject even a quoted answer.
        return [
            Hit(self.docs[i], float(scores[i]))
            for i in ordered
            if self.registry.get(self.docs[i].key) == self.docs[i]
        ]

    @staticmethod
    def suggestions(hits: list[Hit], limit: int = 4) -> list[Intent]:
        """Only these public enum labels can cross the optional language-model boundary."""
        return list(
            dict.fromkeys(
                h.item.topic for h in hits if h.score > 0.04 and APPROVED.get(h.item.key) == h.item
            )
        )[:limit]

    def references(self, hits: list[Hit], c: Context, subject: str | None = None) -> list[dict]:
        selected = [r for r in hits if self.registry.get(r.item.key) == r.item]
        methods = [r for r in selected if not r.item.zone_id]
        match = [r for r in methods if r.item.topic == c.intent]
        if c.intent == Intent.HELP and subject:
            match = [r for r in methods if r.item.key == subject]
        elif c.intent == Intent.HELP and methods:
            match = (
                methods[:2]
                if methods[0].score >= 0.08
                else [r for r in methods if r.item.key == "overview"]
            )
        elif match:
            match = match[:1] + [x for x in match[1:2] if x.score > 0.05]
        if c.intent in (
            Intent.REPORT,
            Intent.MAP,
            Intent.COMPARE,
            Intent.FORECAST,
            Intent.FLEET,
            Intent.EXPLAIN,
        ):
            secondary = (
                Intent.FORECAST
                if c.intent in (Intent.FORECAST, Intent.EXPLAIN, Intent.FLEET)
                else Intent.STATS
            )
            match += [r for r in methods if r.item.topic == secondary and r not in match][:1]
        if not match:
            match = [r for r in methods if r.item.key == "overview"]
        places = [r for r in selected if r.item.zone_id in c.area.ids]
        return [h.describe() for h in [*match[:2], *places[:2]]]
