"""Apply the predeclared consistency rules before calculating any timing ratios."""

from statistics import median

import numpy as np

from .observe import Unavailable

MODELS = {"ridge", "boost", "mlp"}


def quality(
    task: str, reference: np.ndarray, test: np.ndarray, labels: np.ndarray | None = None
) -> dict:
    if test.shape != reference.shape:
        return {"passed": False, "reason": "shape mismatch"}
    if not np.isfinite(test).all() or not np.isfinite(reference).all():
        return {"passed": False, "reason": "nonfinite result"}
    if task in {"group", "trailing"}:
        if test.dtype.kind not in "iu" or reference.dtype.kind not in "iu":
            return {"passed": False, "reason": "non-integer result"}
        mismatch = int(np.count_nonzero(test != reference))
        return {
            "passed": mismatch == 0,
            "differences": mismatch,
            "max_abs": int(np.abs(test - reference).max()),
        }
    if task == "nearest":
        differences = int(np.count_nonzero(test[:, 0] != reference[:, 0]))
        maximum = float(np.abs(test[:, 1] - reference[:, 1]).max())
        return {
            "passed": differences == 0 and maximum < 0.001,
            "different_sites": differences,
            "max_abs_m": maximum,
        }
    if task not in MODELS or labels is None or labels.shape != test.shape:
        raise ValueError("Model comparisons need paired labels")
    if np.any(test < 0) or np.any(reference < 0) or not np.isfinite(labels).all():
        return {"passed": False, "reason": "invalid prediction or label"}
    delta = np.abs(test.astype("float64") - reference.astype("float64"))
    reference_loss = float(np.mean(np.abs(reference - labels)))
    test_loss = float(np.mean(np.abs(test - labels)))
    margin = max(0.03, 0.03 * reference_loss)
    passed = (
        delta.max() < 0.001
        if task == "ridge"
        else (delta.mean() <= 0.25 and abs(test_loss - reference_loss) <= margin)
    )
    return {
        "passed": bool(passed),
        "max_abs": float(delta.max()),
        "prediction_mad": float(delta.mean()),
        "mae_reference": reference_loss,
        "mae_trial": test_loss,
        "mae_change": test_loss - reference_loss,
        "mae_margin": None if task == "ridge" else margin,
    }


def summary(rows: list[dict]) -> dict:
    return {
        k: {
            "median": median(x[k] for x in rows),
            "min": min(x[k] for x in rows),
            "max": max(x[k] for x in rows),
        }
        for k in ("total", "input", "compute", "output")
    }


def compare(task: str, base: dict, other: dict, folder) -> dict:
    result = {"task": task, "size": base["size"], "base": base["engine"], "other": other["engine"]}
    if any(
        base[key] != other[key] for key in ("release", "input", "size", "host", "spec", "repeats")
    ):
        return result | {"eligible": False, "reason": "mismatched conditions"}
    if base.get("device") != "cpu":
        raise ValueError("A CPU reference is required")
    with (
        np.load(folder / base["output"], allow_pickle=False) as a,
        np.load(folder / other["output"], allow_pickle=False) as b,
    ):
        from .sources import array_hash

        if array_hash(a["values"]) != base["digest"] or array_hash(b["values"]) != other["digest"]:
            raise ValueError("Corrupt benchmark artifact")
        if not np.array_equal(a["labels"], b["labels"]):
            raise ValueError("Held-out labels changed")
        check = quality(task, a["values"], b["values"], a["labels"] if task in MODELS else None)
    eligible = check["passed"] and all(r["stable"] for r in (base, other))
    result.update(eligible=eligible, consistency=check)
    if eligible:
        a_ms = base["times_ms"]["total"]["median"]
        b_ms = other["times_ms"]["total"]["median"]
        if min(a_ms, b_ms) <= 0:
            raise Unavailable("No positive timing")
        ratio = a_ms / b_ms
        result.update(
            reference_ms=a_ms,
            other_ms=b_ms,
            median_ratio=ratio,
            faster=other["engine"]
            if ratio > 1.05
            else base["engine"]
            if ratio < 1 / 1.05
            else "similar",
        )
    return result
