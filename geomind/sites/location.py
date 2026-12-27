"""Exact small-p location-allocation on a fixed candidate universe."""

from dataclasses import dataclass
from itertools import combinations, islice
from typing import Literal

import numpy as np


@dataclass(frozen=True)
class Choice:
    indexes: tuple[int, ...]
    evaluated: int
    admitted: int
    mean_seconds: float
    people: float
    spend: float


def solve(
    seconds: np.ndarray,
    population: np.ndarray,
    threshold: int,
    p: int,
    objective: Literal["p_median", "max_cover"],
    *,
    existing: np.ndarray | None = None,
    fixed: tuple[int, ...] = (),
    prices: np.ndarray | None = None,
    budget: float | None = None,
) -> Choice | None:
    """Return a globally optimal subset under these constraints, or None if no such subset exists.

    Candidate order is a deterministic final tie-break. Rank or sort before calling.
    """
    if (
        seconds.ndim != 2
        or seconds.shape[1:] != population.shape
        or not 1 <= p <= 3
        or len(seconds) > 40
    ):
        raise ValueError("Use up to 40 rows and choose one to three sites")
    if objective not in ("p_median", "max_cover") or threshold <= 0:
        raise ValueError("Invalid location objective")
    if (
        not np.isfinite(seconds).all()
        or (seconds < 0).any()
        or not np.isfinite(population).all()
        or (population < 0).any()
        or population.sum() <= 0
    ):
        raise ValueError("Invalid costs or population")
    if existing is not None and (
        existing.shape != population.shape or np.isnan(existing).any() or (existing < 0).any()
    ):
        raise ValueError("Invalid baseline")
    if (
        len(set(fixed)) != len(fixed)
        or not set(fixed) <= set(range(len(seconds)))
        or len(fixed) > p
    ):
        raise ValueError("Invalid required candidates")
    if budget is not None and (not np.isfinite(budget) or budget < 0 or prices is None):
        raise ValueError("Require a non-negative budget and complete cost assumptions")
    if prices is None:
        prices = np.zeros(len(seconds))
    if prices.shape != (len(seconds),) or (prices < 0).any() or not np.isfinite(prices).all():
        raise ValueError("Invalid prices")
    total = population.sum()
    travel = seconds if existing is None else np.minimum(seconds, existing)
    optional = [i for i in range(len(seconds)) if i not in fixed]
    it = combinations(optional, p - len(fixed))
    best = None
    key = None
    scanned = feasible = 0
    # At p=3 the 40-site study has 9,880 possible sets. Avoid a sets × sites × units tensor.
    while group := list(islice(it, 24)):
        scanned += len(group)
        picks = np.array([sorted((*fixed, *items)) for items in group], dtype="i4")
        cost = prices[picks].sum(axis=1)
        if budget is not None:
            ok = cost <= budget + 1.0e-8
            if not ok.any():
                continue
            picks, cost = picks[ok], cost[ok]
        feasible += len(picks)
        elapsed = travel[picks[:, 0]]
        for j in range(1, p):
            np.minimum(elapsed, travel[picks[:, j]], out=elapsed)
        means = np.einsum("ij,j->i", elapsed, population, dtype="float64") / total
        cover = np.einsum("ij,j->i", elapsed <= threshold, population, dtype="float64")
        order = (means, -cover) if objective == "max_cover" else (-cover, means)
        idx = int(np.lexsort((cost, *order))[0])
        selection = tuple(map(int, picks[idx]))
        priority = (float(order[1][idx]), float(order[0][idx]), float(cost[idx]), selection)
        if key is None or priority < key:
            key = priority
            best = (selection, float(means[idx]), float(cover[idx]), float(cost[idx]))
    if best is None:
        return None
    return Choice(best[0], scanned, feasible, best[1], best[2], best[3])
