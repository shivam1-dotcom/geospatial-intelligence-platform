"""Shared, bounded prediction and validation with weighted overlap-add."""

from collections.abc import Callable, Sequence

import numpy as np

from geomind.satellite.metrics import BINARY, confusion, metrics, segment_scores
from geomind.satellite.split import PATCH, Tile, change_label

Predictor = Callable[[np.ndarray], np.ndarray]


def starts(n: int, size: int, stride: int) -> list[int]:
    if n < size or not 0 < stride <= size:
        raise ValueError("Expected full windows with no gaps")
    origin = list(range(0, n - size + 1, stride))
    if origin[-1] != n - size:
        origin.append(n - size)
    return origin


def sliding(
    x: np.ndarray,
    predict: Predictor,
    classes: int,
    size: int = PATCH,
    stride: int = PATCH // 2,
    batch: int = 8,
) -> np.ndarray:
    """Stack patches from a raw C×H×W input. Output per-class probabilities."""
    if x.ndim != 3 or classes < 2 or batch < 1 or size < 2:
        raise ValueError("Invalid inference settings")
    _, h, w = x.shape
    coords = [(i, j) for i in starts(h, size, stride) for j in starts(w, size, stride)]
    v = np.hanning(size + 2)[1:-1].astype("float32")
    weights = np.maximum(0.05, v[:, None] * v[None, :])
    total = np.zeros((h, w), dtype="float32")
    accum = np.zeros((classes, h, w), dtype="float32")
    for pos in range(0, len(coords), batch):
        parts = coords[pos : pos + batch]
        patch = np.stack([x[:, i : i + size, j : j + size] for i, j in parts])
        out = predict(patch)
        if (
            out.shape != (len(parts), classes, size, size)
            or not np.isfinite(out).all()
            or out.min() < -1e-6
            or not np.allclose(out.sum(axis=1), 1, atol=1e-5)
        ):
            raise ValueError("Invalid patch probabilities")
        for (i, j), p in zip(parts, out, strict=True):
            accum[:, i : i + size, j : j + size] += weights * p
            total[i : i + size, j : j + size] += weights
    if (total <= 0).any():
        raise AssertionError("Uncovered portion of raster")
    accum /= total
    return accum


def paired_input(raw: np.ndarray) -> np.ndarray:
    if raw.ndim != 4 or raw.shape[0] != 2:
        raise ValueError("Expected paired dates")
    return raw.reshape(-1, *raw.shape[-2:])


def assess(tiles: Sequence[Tile], predict: Predictor) -> dict:
    """Score each core independently. No context from another geographical split."""
    matrices = np.zeros((2, 3, 3), dtype="int64")
    direct = np.zeros((2, 2), dtype="int64")
    blocks = {}
    for t in tiles:
        pred = np.stack([np.argmax(predict(x), axis=0) + 1 for x in t.raw])
        score = np.stack([confusion(y, p) for y, p in zip(t.labels, pred, strict=True)])
        blocks[t.name] = metrics(score.sum(axis=0))
        matrices += score
        direct += confusion(change_label(t.labels), change_label(pred), 2)
    return {
        **segment_scores(matrices),
        "post_classification_change": metrics(direct, BINARY),
        "blocks": blocks,
    }


def change_arrays(tiles: Sequence[Tile], predict: Predictor) -> tuple[np.ndarray, np.ndarray]:
    actual = np.stack([change_label(t.labels) for t in tiles])
    values = np.stack([predict(paired_input(t.raw))[1] for t in tiles])
    return actual, values


def score_change(truth: np.ndarray, prob: np.ndarray, cut: float) -> dict:
    from sklearn.metrics import average_precision_score

    valid = truth > 0
    pred = (prob >= cut).astype("uint8") + 1
    return {
        **metrics(confusion(truth, pred, 2), BINARY),
        "cut": cut,
        "average_precision": float(average_precision_score(truth[valid] == 2, prob[valid])),
        "prevalence": float((truth[valid] == 2).mean()),
    }
