"""Tabular land-cover baseline and non-executable array representation for replay."""

from dataclasses import asdict
from pathlib import Path
from time import perf_counter

import numpy as np
import sklearn
from sklearn.ensemble import RandomForestClassifier

from geomind.io import checksum, staged, write_json
from geomind.satellite.grid import FEATURES
from geomind.satellite.infer import assess
from geomind.satellite.split import SEED, Normalizer, Tile, archive, load_split, version

NAME = "random_forest"


def sample(
    training: list[Tile], norm: Normalizer, limit: int = 144000
) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(SEED)
    frames = []
    targets = []
    # Sample from observed labels without touching any held-out pixel.
    for t in training:
        ids = np.flatnonzero(t.labels)
        ids = rng.choice(ids, min(len(ids), limit // len(training)), replace=False)
        x = norm.apply(t.raw).transpose(0, 2, 3, 1).reshape(-1, len(FEATURES))
        frames.append(x[ids])
        targets.append(t.labels.ravel()[ids])
    return np.vstack(frames), np.concatenate(targets)


def pixels(x: np.ndarray) -> np.ndarray:
    return np.ascontiguousarray(np.moveaxis(x, 0, -1).reshape(-1, x.shape[0]), dtype="float32")


def pack(model: RandomForestClassifier, path: Path) -> None:
    """Flat, bounded forest. Node order, float64 cuts and leaf probabilities match sklearn."""
    if model.classes_.tolist() != [1, 2, 3]:
        raise ValueError("All optical classes required")
    offsets = []
    links = []
    features = []
    cuts = []
    leaves = []
    count = 0
    for estimator in model.estimators_:
        t = estimator.tree_
        offsets.append(count)
        child = np.column_stack([t.children_left, t.children_right])
        links.append(np.where(child < 0, -1, child + count))
        features.append(t.feature)
        cuts.append(t.threshold)
        values = t.value[:, 0, :].astype("float64")
        # Internal nodes do not contribute. Store only reachable leaf distributions.
        values[t.children_left >= 0] = 0
        leaves.append(values / np.maximum(values.sum(1, keepdims=True), 1e-12))
        count += int(t.node_count)
    with staged(path) as tmp:
        np.savez_compressed(
            tmp,
            roots=np.array(offsets, dtype="int32"),
            edges=np.vstack(links).astype("int32"),
            features=np.concatenate(features).astype("int16"),
            cuts=np.concatenate(cuts),
            distribution=np.vstack(leaves),
        )


class Portable:
    def __init__(self, path: Path, norm: Normalizer):
        self.norm = norm
        with np.load(path, allow_pickle=False) as data:
            self.roots = data["roots"]
            self.edges = data["edges"]
            self.feature = data["features"]
            self.cut = data["cuts"]
            self.distribution = data["distribution"]
        n = len(self.cut)
        if (
            not 1 <= len(self.roots) <= 256
            or not 1 <= n <= 3_000_000
            or self.edges.shape != (n, 2)
            or self.feature.shape != (n,)
            or self.distribution.shape != (n, 3)
            or self.roots.min() < 0
            or self.roots.max() >= n
            or not np.isfinite(self.cut).all()
            or not np.isfinite(self.distribution).all()
        ):
            raise ValueError("Invalid forest dimensions")
        leaf = self.edges[:, 0] < 0
        if (
            np.any(self.edges[leaf] != -1)
            or np.any(self.edges[~leaf] >= n)
            or np.any(self.edges[~leaf] <= np.flatnonzero(~leaf)[:, None])
            or np.any(self.feature[~leaf] < 0)
            or np.any(self.feature[~leaf] >= len(FEATURES))
            or not np.allclose(self.distribution[leaf].sum(axis=1), 1)
            or (self.distribution[leaf] < 0).any()
        ):
            raise ValueError("Invalid forest nodes")

    def evaluate(self, x: np.ndarray) -> np.ndarray:
        if x.ndim != 2 or x.shape[1] != len(FEATURES) or not np.isfinite(x).all():
            raise ValueError("Invalid feature vectors")
        scores = np.zeros((len(x), 3), dtype="float64")
        rows = np.arange(len(x))
        for root in self.roots:
            current = np.full(len(x), root, dtype="int32")
            active = rows
            for _ in range(33):
                active = active[self.edges[current[active], 0] >= 0]
                if not len(active):
                    break
                nodes = current[active]
                side = (x[active, self.feature[nodes]] > self.cut[nodes]).astype("intp")
                current[active] = self.edges[nodes, side]
            else:
                raise ValueError("Excessive tree depth")
            scores += self.distribution[current]
        return scores / len(self.roots)

    def predict(self, x: np.ndarray) -> np.ndarray:
        matrix = pixels(self.norm.apply(x))
        parts = [self.evaluate(matrix[i : i + 32768]) for i in range(0, len(matrix), 32768)]
        return np.vstack(parts).T.reshape(3, *x.shape[-2:]).astype("float32")


def run(home: Path, model_dir: Path, report_dir: Path) -> dict:
    root, meta = archive(home)
    begin = perf_counter()
    train = load_split(root, "train")
    norm = Normalizer.fit(train)
    x, y = sample(train, norm)
    del train
    val = load_split(root, "validation")
    results = []
    best = -1.0
    winner = None
    params = {
        "n_estimators": 48,
        "max_depth": 16,
        "min_samples_leaf": 4,
        "max_features": "sqrt",
        "max_samples": 0.8,
        "random_state": SEED,
        "n_jobs": 1,
    }
    for balance in (None, "balanced_subsample"):
        start = perf_counter()
        candidate = RandomForestClassifier(**params, class_weight=balance)
        candidate.fit(x, y)
        fit = perf_counter() - start

        def probability(block: np.ndarray, m=candidate) -> np.ndarray:
            return m.predict_proba(pixels(norm.apply(block))).T.reshape(3, *block.shape[-2:])

        stats = assess(val, probability)
        value = stats["pooled"]["mean_iou"]
        results.append({"class_weight": balance, "fit_seconds": fit, "validation": stats})
        print(NAME, balance, "validation", value, flush=True)
        if value > best:
            winner = candidate
            best = value
    if winner is None:
        raise ValueError("No forest selected")
    del val
    weight_path = model_dir / (NAME + ".npz")
    pack(winner, weight_path)
    portable = Portable(weight_path, norm)
    probe = x[::17]
    error = float(np.abs(winner.predict_proba(probe) - portable.evaluate(probe)).max())
    if error > 1e-10:
        raise AssertionError("Stored tree round trip mismatch")

    def selected(block: np.ndarray) -> np.ndarray:
        return winner.predict_proba(pixels(norm.apply(block))).T.reshape(3, *block.shape[-2:])

    result = {
        "name": NAME,
        "split": version(meta),
        "archive": meta["id"],
        "algorithm": "sklearn RandomForestClassifier",
        "library": sklearn.__version__,
        "params": {**params, "class_weight": winner.class_weight},
        "normalization": asdict(norm),
        "sample": len(x),
        "class_counts": np.bincount(y)[1:].tolist(),
        "validation_candidates": results,
        "validation_iou": best,
        "test": assess(load_split(root, "test"), selected),
        "sha256": checksum(weight_path),
        "artifact_bytes": weight_path.stat().st_size,
        "verified_vectors": len(probe),
        "maximum_error": error,
        "seconds": perf_counter() - begin,
    }
    write_json(report_dir / (NAME + ".json"), result)
    print(NAME, "test", result["test"]["pooled"]["mean_iou"], flush=True)
    return result
