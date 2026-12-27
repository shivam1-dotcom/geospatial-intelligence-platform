"""Describe historic reviews and independent single-cell perturbation challenges."""

import numpy as np
import pandas as pd

from geomind.anomalies.ranks import ALPHA, COLUMNS, review

EVENTS = (
    (
        "2024-06-09",
        "Fifth Avenue",
        (43, 161, 162, 163, 236, 237),
        "https://ny1.com/nyc/all-boroughs/news/2024/06/09/new-yorkers-celebrate-at-annual-puerto-rican-day-parade",
    ),
    (
        "2024-06-30",
        "Lower Fifth Avenue and Village",
        (90, 113, 114, 158, 234, 249),
        "https://www.nyc.gov/assets/cecm/downloads/pdf/june-2024-pride-street-closures-info.pdf",
    ),
)


def case_studies(
    times: pd.DatetimeIndex, ids: list[int], y: np.ndarray, flags: np.ndarray
) -> list[dict]:
    """Keep dates, zone sets, comparison Sundays and hours fixed for both events."""
    out = []
    dates = times.strftime("%Y-%m-%d").to_numpy()
    for day, area, zones, url in EVENTS:
        which = np.array([ids.index(k) for k in zones])
        period = (times.dayofweek == 6) & (times.hour >= 10) & (times.hour < 17)
        dates_in_period = np.unique(dates[period])
        if day not in dates_in_period or len(dates_in_period) < 2:
            raise ValueError("Need the prespecified comparison Sundays")
        rows = []
        for d in dates_in_period:
            mask = period & (dates == d)
            a, b = y[mask][:, which], flags[mask][:, which]
            if len(a) != 7 * 4:
                raise ValueError("Expected 28 quarters in each event window")
            rows.append(
                {
                    "day": str(d),
                    "window_count": int(a.size),
                    "pickups": int(a.sum()),
                    "spikes": int((b > 0).sum()),
                    "declines": int((b < 0).sum()),
                    "reviews": int((b != 0).sum()),
                }
            )
        chosen = next(r for r in rows if r["day"] == day)
        other = [r for r in rows if r["day"] != day]
        baseline = {
            k: float(np.mean([o[k] for o in other]))
            for k in ("pickups", "spikes", "declines", "reviews")
        }
        out.append(
            {
                "date": day,
                "area": area,
                "zone_ids": list(zones),
                "source": url,
                "event": chosen,
                "other_sundays_mean": baseline,
                "comparisons": other,
            }
        )
    return out


def frequencies(tails: np.ndarray, difference: np.ndarray, z: np.ndarray) -> dict:
    if tails.shape != (*difference.shape, len(COLUMNS)):
        raise ValueError("Invalid review matrix")
    detail = {}
    for i, key in enumerate(COLUMNS):
        column = tails[..., i]
        select = review(column, difference, z)
        detail[key] = {
            "tail_count": int((column <= ALPHA).sum()),
            "tail_rate": float((column <= ALPHA).mean()),
            "reviews": int(select.sum()),
            "rate": float(select.mean()),
            "up": int((select & (difference > 0)).sum()),
            "down": int((select & (difference < 0)).sum()),
        }
    return detail


def overlaps(tails: np.ndarray) -> dict:
    """Jaccard overlap of raw detector tails, before magnitude gating."""
    mask = (tails <= ALPHA).reshape(-1, len(COLUMNS)).astype("float32")
    counts = mask.T @ mask
    union = np.diag(counts)[:, None] + np.diag(counts)[None, :] - counts
    return {
        k: {
            m: float(counts[i, j] / union[i, j]) if union[i, j] else None
            for j, m in enumerate(COLUMNS)
        }
        for i, k in enumerate(COLUMNS)
    }


def evaluate(
    times: pd.DatetimeIndex,
    ids: list[int],
    y: np.ndarray,
    expected: np.ndarray,
    z: np.ndarray,
    numerators: np.ndarray,
    denominators: np.ndarray,
) -> tuple[dict, np.ndarray]:
    if y.shape != expected.shape or z.shape != y.shape or y.shape != (len(times), len(ids)):
        raise ValueError("Mismatched evaluation windows")
    delta = y - expected
    tails = numerators / denominators
    checked = review(tails[:, :, -1], delta, z)
    direction = (np.sign(delta) * checked).astype(np.int8)
    by_day = []
    for d in np.unique(times.day):
        idx = times.day == d
        by_day.append(
            {
                "day": int(d),
                "reviews": int(checked[idx].sum()),
                "spikes": int((direction[idx] > 0).sum()),
                "declines": int((direction[idx] < 0).sum()),
            }
        )
    by_hour = [int(checked[times.hour == hour].sum()) for hour in range(24)]
    by_volume = {}
    for left, right in ((0, 1), (1, 5), (5, 20), (20, np.inf)):
        mask = (expected >= left) & (expected < right)
        by_volume[str(left)] = {
            "n": int(mask.sum()),
            "reviews": int(checked[mask].sum()),
            "rate": float(checked[mask].mean()) if mask.any() else None,
        }
    # Count consecutive same-direction quarters as one descriptive episode per location.
    start = checked.copy()
    start[1:] &= direction[1:] != direction[:-1]
    lo = np.where(checked, tails[:, :, -1], np.inf)
    examples = []
    for sign in (1, -1):
        keep = np.flatnonzero((direction == sign).ravel())
        order = np.lexsort((-abs(delta.ravel()[keep]), lo.ravel()[keep]))
        for ix in keep[order[:8]]:
            t, j = divmod(int(ix), len(ids))
            examples.append(
                {
                    "zone_id": ids[j],
                    "start": times[t].isoformat(),
                    "observed": int(y[t, j]),
                    "expected": float(expected[t, j]),
                    "tail": float(lo[t, j]),
                    "z": float(z[t, j]),
                }
            )
    return {
        "n": int(y.size),
        "reviews": frequencies(tails, delta, z),
        "episodes": int(start.sum()),
        "zones_with_reviews": int(checked.any(0).sum()),
        "max_simultaneous": int(checked.sum(1).max()),
        "raw_tail_jaccard": overlaps(tails),
        "by_day": by_day,
        "by_hour": by_hour,
        "by_mean_from": by_volume,
        "examples": examples,
        "event_windows": case_studies(times, ids, y, direction),
    }, direction
