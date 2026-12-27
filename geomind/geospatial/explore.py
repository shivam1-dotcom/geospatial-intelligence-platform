"""Descriptive analysis. Never use full-study summaries as predictors."""

from typing import Any

import holidays
import numpy as np
import pandas as pd

from geomind.config import Settings
from geomind.geospatial.statistics import Mode, spatial_tests, weights
from geomind.io import write_json
from geomind.lake.panel import Panel


def explore(cfg: Settings, permutations: int = 999) -> dict[str, Any]:
    panel = Panel.read(cfg)
    ts = panel.times
    zone = panel.zones
    valid = np.isfinite(panel.counts).all(axis=1)
    series = pd.DataFrame(
        {"pickups": panel.counts[valid].sum(axis=1, dtype="float64")}, index=ts[valid]
    )
    calendar = holidays.US(years=set(ts.year))
    observed = series.index
    totals = np.nansum(panel.counts, axis=0, dtype="float64")
    arrivals = np.nansum(panel.arrivals, axis=0, dtype="float64")

    def profile(key: Any) -> dict:
        return {
            str(k): {
                "bins": len(v),
                "mean_per_bin": round(float(v.pickups.mean()), 3),
                "total": int(v.pickups.sum()),
            }
            for k, v in series.groupby(key)
        }

    modes: tuple[Mode, ...] = ("knn", "queen", "distance")
    diagnostics = {
        mode: spatial_tests(np.log1p(totals), weights(zone, mode), permutations) for mode in modes
    }
    profile_by_zone = [
        {
            "zone_id": int(r.zone_id),
            "name": r.name,
            "borough": r.borough,
            "pickups": int(totals[i]),
            "arrivals": int(arrivals[i]),
            "net_inflow": int(arrivals[i] - totals[i]),
            "pickups_per_km2": round(float(totals[i] / r.area_km2), 2),
            "airport": r.zone_id in (1, 132, 138),
        }
        for i, r in enumerate(zone.itertuples())
    ]
    result = {
        "dataset": panel.dataset,
        "period": [str(ts[0]), str(ts[-1])],
        "quarter_hours": len(series),
        "source": "NYC TLC Yellow Taxi",
        "kind": "Retrospective recorded pickups",
        "hour": profile(observed.hour),
        "weekday": profile(observed.dayofweek),
        "day": profile(observed.date),
        "weekend": profile(observed.dayofweek >= 5),
        "holiday": profile([d in calendar for d in observed.date]),
        "zones": profile_by_zone,
        "spatial": diagnostics,
    }
    write_json(cfg.gold / "exploration.json", result)
    return result
