"""Temporal holdout for a discrete distribution on a fixed set of fine location cells."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

SCALES = (7, 8, 9, 10)
MIX = 0.10
SEED = 42
BOOTSTRAPS = 1999
BLOCK = 7


@dataclass(frozen=True)
class Forecast:
    probability: np.ndarray
    hits: np.ndarray
    groups: int
    training_reports: int


def density(labels: np.ndarray, train: np.ndarray, mix: float) -> Forecast:
    """Fit a grouped empirical distribution and spread its mass over eligible children."""
    if (
        labels.ndim != 1
        or not labels.size
        or labels.dtype.kind not in "iu"
        or train.ndim != 1
        or not train.size
        or train.dtype.kind not in "iu"
        or train.min() < 0
        or train.max() >= len(labels)
        or not 0 < mix <= 1
    ):
        raise ValueError("Invalid training locations, target labels or mixture")
    unique, inverse, size = np.unique(labels, return_inverse=True, return_counts=True)
    count = np.bincount(inverse[train], minlength=unique.size)
    hits = count[inverse]
    p = (1 - mix) * (hits / size[inverse]) / train.size + mix / labels.size
    if (p <= 0).any() or not np.isclose(p.sum(), 1, atol=1e-12, rtol=0):
        raise ValueError("Location probabilities must be positive and sum to one")
    return Forecast(p, hits, len(unique), len(train))


def capture_weights(p: np.ndarray, fraction: float = 0.1) -> np.ndarray:
    """Include fractional boundary ties, so relabelling tied cells changes no result."""
    if (
        p.ndim != 1
        or not p.size
        or not np.isfinite(p).all()
        or (p < 0).any()
        or not 0 < fraction <= 1
    ):
        raise ValueError("Invalid probability or fraction")
    n = len(p) * fraction
    pos = len(p) - int(np.ceil(n))
    threshold = np.partition(p, pos)[pos]
    ties = p == threshold
    include = p > threshold
    return include.astype(float) + ties * ((n - include.sum()) / ties.sum())


def losses(model: Forecast, events: np.ndarray) -> np.ndarray:
    if (
        events.ndim != 1
        or not events.size
        or events.dtype.kind not in "iu"
        or events.min() < 0
        or events.max() >= len(model.probability)
    ):
        raise ValueError("Invalid evaluation locations")
    return -np.log(model.probability[events])


def metrics(model: Forecast, events: np.ndarray) -> dict:
    nll = losses(model, events)
    p = model.probability
    return {
        "groups": model.groups,
        "training_reports": model.training_reports,
        "mean_nats": float(nll.mean()),
        "gain_over_uniform_nats": float(np.log(len(p)) - nll.mean()),
        "top_decile_capture": float(capture_weights(p)[events].mean()),
        "zero_training_group_fraction": float((model.hits[events] == 0).mean()),
    }


def block_days(
    n_days: int, block: int = BLOCK, repeats: int = BOOTSTRAPS, seed: int = SEED
) -> np.ndarray:
    if not 1 <= block <= n_days or repeats < 2:
        raise ValueError("Invalid resampling plan")
    blocks = (n_days + block - 1) // block
    rng = np.random.default_rng(seed)
    starts = rng.integers(n_days, size=(repeats, blocks, 1))
    return ((starts + np.arange(block)) % n_days).reshape(repeats, -1)[:, :n_days]


def paired(delta: np.ndarray, days: np.ndarray, samples: np.ndarray) -> dict:
    """Compare event losses after resampling entire calendar days with common multiplicities."""
    if (
        samples.ndim != 2
        or min(samples.shape) < 1
        or samples.dtype.kind not in "iu"
        or samples.min() < 0
        or samples.max() >= samples.shape[1]
        or days.ndim != 1
        or days.dtype.kind not in "iu"
        or not len(days)
        or days.min() < 0
        or days.max() >= samples.shape[1]
        or delta.shape != days.shape
        or not np.isfinite(delta).all()
    ):
        raise ValueError("Mismatched events, days or resamples")
    n = samples.shape[1]
    daily_n = np.bincount(days, minlength=n)
    daily = np.bincount(days, weights=delta, minlength=n)
    den = daily_n[samples].sum(axis=1)
    if (den == 0).any():
        raise ValueError("Empty resampled month")
    means = daily[samples].sum(axis=1) / den
    low, high = np.quantile(means, [0.025, 0.975])
    return {
        "delta_nats": float(delta.mean()),
        "low": float(low),
        "high": float(high),
        "dates_lower": int((daily < 0).sum()),
        "dates_higher": int((daily > 0).sum()),
        "dates_tied": int(((daily == 0) & (daily_n > 0)).sum()),
    }


def evaluate(
    groups: dict[int, np.ndarray], events: np.ndarray, months: np.ndarray, dates: np.ndarray
) -> dict:
    if (
        events.shape != months.shape
        or months.shape != dates.shape
        or months.ndim != 1
        or months.dtype.kind not in "iu"
        or set(months) != set(range(1, 7))
        or dates.dtype.kind not in "iu"
        or dates.min() < 1
        or dates.max() > 31
        or set(groups) != set(SCALES)
        or len({len(v) for v in groups.values()}) != 1
    ):
        raise ValueError("Invalid resolution or comparison calendar")
    valid = events[months == 5]
    final = events[months == 6]
    day = dates[months == 6] - 1
    plans = block_days(30)
    # Freeze the winner using the single planned training period and May only.
    fits = {s: density(groups[s], events[months <= 3], MIX) for s in SCALES}
    may = {s: metrics(fits[s], valid) for s in SCALES}
    chosen = min(SCALES, key=lambda s: (may[s]["mean_nats"], s))
    baseline = losses(fits[7], final)
    june = {
        str(s): {
            **metrics(fits[s], final),
            "vs_7": paired(losses(fits[s], final) - baseline, day, plans),
        }
        for s in SCALES
    }
    cutoff = losses(fits[chosen], final) - baseline
    daily = [
        {"day": i + 1, "events": int((day == i).sum()), "sum_delta": float(cutoff[day == i].sum())}
        for i in range(30)
    ]
    variants = []
    for last, mix in ((1, MIX), (2, MIX), (3, 0.05), (3, 0.25)):
        variants.append(
            {
                "training_end_month": last,
                "mix": mix,
                "june": {
                    str(s): metrics(density(groups[s], events[months <= last], mix), final)
                    for s in SCALES
                },
            }
        )
    return {
        "calendar": {"train": [1, 2, 3], "excluded": [4], "select": [5], "test": [6]},
        "smoothing": MIX,
        "support": len(groups[10]),
        "uniform_nats": float(np.log(len(groups[10]))),
        "may": {str(s): v for s, v in may.items()},
        "choice": chosen,
        "june": june,
        "primary": june[str(chosen)]["vs_7"],
        "primary_by_day": daily,
        "resampling": {
            "seed": SEED,
            "block_days": BLOCK,
            "samples": BOOTSTRAPS,
            "method": "Circular date blocks, event-weighted percentile interval",
        },
        "sensitivity": variants,
    }
