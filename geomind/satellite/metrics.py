"""Confusion and paired threshold metrics with an explicit unknown label."""

import numpy as np

from geomind.satellite.prepare import CLASSES

BINARY = ("stable", "changed")


def confusion(truth: np.ndarray, predicted: np.ndarray, n: int = 3) -> np.ndarray:
    if truth.shape != predicted.shape or n < 2:
        raise ValueError("Label dimensions must agree")
    take = truth != 0
    a = truth[take].astype("int64")
    b = predicted[take].astype("int64")
    if (a < 1).any() or (a > n).any() or (b < 1).any() or (b > n).any():
        raise ValueError("Invalid prediction on supported cell")
    return np.bincount((a - 1) * n + b - 1, minlength=n * n).reshape(n, n)


def metrics(counts: np.ndarray, labels: tuple[str, ...] = CLASSES) -> dict:
    if counts.shape != (len(labels), len(labels)) or (counts < 0).any() or counts.sum() <= 0:
        raise ValueError("Require nonempty observed class counts")
    by_class = {}
    tp = counts.diagonal()
    for k, name in enumerate(labels):
        correct = int(tp[k])
        actual = int(counts[k].sum())
        assigned = int(counts[:, k].sum())
        union = actual + assigned - correct
        f1 = 2 * correct / (actual + assigned) if union else None
        by_class[name] = {
            "support": actual,
            "predicted": assigned,
            "precision": correct / assigned if assigned else None,
            "recall": correct / actual if actual else None,
            "iou": correct / union if union else None,
            "dice": f1,
            "f1": f1,
        }
    return {
        "n": int(counts.sum()),
        "accuracy": float(tp.sum() / counts.sum()),
        "mean_iou": float(np.mean([v["iou"] for v in by_class.values() if v["iou"] is not None])),
        "macro_f1": float(np.mean([v["f1"] for v in by_class.values() if v["f1"] is not None])),
        "classes": by_class,
        "order": list(labels),
        "confusion": counts.tolist(),
    }


def segment_scores(counts: np.ndarray) -> dict:
    if counts.shape != (2, len(CLASSES), len(CLASSES)):
        raise ValueError("Expected two years of three-class confusion matrices")
    return {
        "2018": metrics(counts[0]),
        "2023": metrics(counts[1]),
        "pooled": metrics(counts.sum(0)),
    }


def threshold_on_validation(truth: np.ndarray, prob: np.ndarray) -> tuple[float, dict]:
    """Optimize positive-class F1 on 0.001 increments. Prefer a higher threshold on ties."""
    if truth.shape != prob.shape or not np.isfinite(prob).all() or ((prob < 0) | (prob > 1)).any():
        raise ValueError("Expected aligned finite scores in [0,1]")
    if not np.isin(truth, (0, 1, 2)).all() or not (truth == 2).any() or not (truth == 1).any():
        raise ValueError("Require stable and changed validation labels")
    # Bucket by the same float32 grid used for later comparisons.
    cuts = np.arange(1001, dtype="float32") / 1000
    bins = np.searchsorted(cuts, prob, side="right") - 1
    negative, positive = [np.bincount(bins[truth == j], minlength=len(cuts)) for j in (1, 2)]
    tp = positive[::-1].cumsum()[::-1]
    fp = negative[::-1].cumsum()[::-1]
    scores = 2 * tp / (tp + fp + positive.sum())
    ix = int(np.flatnonzero(scores == scores.max())[-1])
    cut = float(cuts[ix])
    result = metrics(confusion(truth, np.where(prob >= cut, 2, 1), 2), BINARY)
    if not np.isclose(result["classes"]["changed"]["f1"], scores[ix]):
        raise AssertionError("Threshold evaluation mismatch")
    return cut, result
