"""Paired sensitivity of simulated service to assumed contribution and movement costs."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from geomind.fleet.contracts import POLICIES

KEY = ["date", "hour", "seed"]
METRICS = ["served", "empty_km", "cost"]
CONTRIBUTION = (0, 5, 6, 8, 10, 15, 20)
PAIRS = (
    ("robust", "forecast"),
    ("robust", "stay"),
    ("forecast", "historical"),
    ("forecast", "stay"),
    ("historical", "stay"),
)
N = 5000
SEED = 42
SPAN = 3


def matched(rows: pd.DataFrame, study: dict) -> dict[str, np.ndarray]:
    """Reject incomplete grids, unmatched streams and departures from the frozen receipt."""
    dimensions = ["date", "hour", "seed", "policy"]
    measures = [*METRICS, "requests", "simulated_shortfall", "vehicles", "moved"]
    if not set(dimensions + measures).issubset(rows.columns):
        raise ValueError("Incomplete fleet record schema")
    grid = pd.MultiIndex.from_product(
        [
            pd.date_range("2024-06-01", "2024-06-30", freq="D").strftime("%Y-%m-%d"),
            study["local_hours"],
            study["seeds"],
            POLICIES,
        ],
        names=dimensions,
    )
    if len(grid) != study["pairs"] * len(POLICIES) or study["days"] != 30:
        raise ValueError("Unexpected study dimensions")
    source = rows.set_index(dimensions)
    if not source.index.is_unique or len(source) != len(grid) or not source.index.isin(grid).all():
        raise ValueError("One row required for every issue, seed and policy")
    frame = source.reindex(grid).reset_index()
    numbers = frame[measures].to_numpy(dtype=float)
    if not np.isfinite(numbers).all() or (numbers < 0).any():
        raise ValueError("Invalid service, supply or movement value")
    counts = frame[["requests", "served", "simulated_shortfall", "vehicles", "moved"]].to_numpy(
        dtype=float
    )
    if not np.equal(counts, counts.astype(np.int64)).all():
        raise ValueError("Expected integer service and fleet counts")
    if not (frame.served + frame.simulated_shortfall == frame.requests).all():
        raise ValueError("Unbalanced request counts")
    if not (frame.groupby(KEY).requests.nunique() == 1).all():
        raise ValueError("Policies received different request counts")
    rules = study["template"]
    if not (frame.vehicles == rules["vehicles"]).all() or (frame.moved > frame.vehicles).any():
        raise ValueError("Inconsistent fleet size")
    # Input distances are rounded to metres, costs to cents at each issue.
    unit = rules["km_cost"] + 60 * rules["minute_cost"] * rules["slowdown"] / rules["speed_kmh"]
    if (abs(frame.empty_km * unit - frame.cost) > 0.00501 + 0.0005 * unit).any():
        raise ValueError("Movement cost disagrees with km and minute assumptions")
    output: dict[str, np.ndarray] = {}
    for name in POLICIES:
        sample = frame.loc[frame.policy == name]
        for field in [*METRICS, "moved", "requests", "simulated_shortfall"]:
            if not np.isclose(
                sample[field].mean(), study["results"][name][field], rtol=0, atol=0.0000051
            ):
                raise ValueError("Policy means differ from the source study")
        output[name] = sample.groupby("date", sort=True)[METRICS].mean().to_numpy()
    return output


def blocks(days: int) -> np.ndarray:
    if days < SPAN:
        raise ValueError("Insufficient calendar support")
    starts = np.random.default_rng(SEED).integers(0, days, size=(N, (days + SPAN - 1) // SPAN))
    return ((starts[:, :, None] + np.arange(SPAN)) % days).reshape(N, -1)[:, :days]


def interval(point: float, sample: np.ndarray) -> dict:
    lower, upper = np.quantile(sample, [0.025, 0.975])
    return {
        "estimate": round(float(point), 6),
        "low": round(float(lower), 6),
        "high": round(float(upper), 6),
    }


def contrast(delta: np.ndarray, draws: np.ndarray) -> dict:
    """Retain dependence across service, distance and cost in every resample."""
    if delta.ndim != 2 or delta.shape[1] != len(METRICS) or not np.isfinite(delta).all():
        raise ValueError("Expected paired daily service, distance and cost")
    mean = delta.mean(axis=0)
    sample = delta[draws].mean(axis=1)
    result: dict[str, Any] = {k: interval(mean[i], sample[:, i]) for i, k in enumerate(METRICS)}
    result["dates_more_served"] = int((delta[:, 0] > 0).sum())
    result["dates_equal_served"] = int((delta[:, 0] == 0).sum())
    # Require the signs to be consistent in every resample before dividing.
    ratio = None
    if (np.all(sample[:, 0] > 0) and np.all(sample[:, 2] > 0)) or (
        np.all(sample[:, 0] < 0) and np.all(sample[:, 2] < 0)
    ):
        ratio = interval(mean[2] / mean[0], sample[:, 2] / sample[:, 0])
    result["crossover_usd"] = ratio
    result["contribution_sensitivity_usd"] = {
        str(c): interval(c * mean[0] - mean[2], c * sample[:, 0] - sample[:, 2])
        for c in CONTRIBUTION
    }
    return result


def sensitivity(rows: pd.DataFrame, study: dict) -> dict:
    daily = matched(rows, study)
    draws = blocks(study["days"])
    return {
        "dataset": study["dataset"],
        "run": study["run"],
        "vehicles": study["template"]["vehicles"],
        "matched_scenarios": study["pairs"],
        "policy_rows": len(rows),
        "observations": "Historical June pickups with synthetic supply, requests, assignment and movement.",
        "scope": "Exploratory reanalysis. USD contribution per additional simulated service is assumed. No measured profit or field effect.",
        "method": {
            "unit": "mean per one-hour scenario",
            "difference": "first minus second",
            "pairing": KEY,
            "resampling": "circular consecutive calendar dates, percentile intervals",
            "days": study["days"],
            "block_days": SPAN,
            "replicates": N,
            "seed": SEED,
            "confidence": 0.95,
            "crossover": "Cost delta divided by service delta only when both keep the same nonzero sign in all draws.",
        },
        "comparisons": {a + "_vs_" + b: contrast(daily[a] - daily[b], draws) for a, b in PAIRS},
    }
