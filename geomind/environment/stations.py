"""Observation, independent forecasting and cross-site interpolation at their true clocks."""

from dataclasses import dataclass
from datetime import date

import numpy as np

from geomind.environment.fields import PROJECT, Variogram, support, weights


def number(x: float, places: int = 5) -> float | None:
    return round(float(x), places) if np.isfinite(x) else None


def vector(a: np.ndarray, places: int = 5) -> list[float | None]:
    if a.ndim != 1:
        raise ValueError("Expected a one-dimensional map field")
    rounded = a.astype(float).round(places)
    out = rounded.astype(object)
    out[~np.isfinite(rounded)] = None
    return out.tolist()


def mean(a: np.ndarray) -> float | None:
    return number(a[np.isfinite(a)].mean()) if np.isfinite(a).any() else None


@dataclass(frozen=True)
class Records:
    first: date
    sites: list[dict]
    arrays: dict[str, np.ndarray]
    info: dict

    def index(self, day: date) -> int:
        i = (day - self.first).days
        if not 0 <= i < len(self.arrays["observed"]):
            raise ValueError("Outside the study period")
        return i

    def snapshot(self, day: date) -> dict:
        i = self.index(day)
        items = [
            {**s, **{key: number(a[i, j]) for key, a in self.arrays.items()}}
            for j, s in enumerate(self.sites)
        ]
        row = self.arrays["observed"][i]
        pred = self.arrays["forecast"][i]
        paired = np.isfinite(row) & np.isfinite(pred)
        return {
            "stations": items,
            "clock": self.info,
            "summary": {
                "reporting": int(np.isfinite(row).sum()),
                "measured_mean": mean(row),
                "forecasts": int(np.isfinite(pred).sum()),
                "forecast_mean": mean(pred),
                "paired": int(paired.sum()),
                "paired_mae": mean(np.abs(row - pred)),
            },
        }

    def series(self, station: str, day: date, days: int) -> dict:
        if not 1 <= days <= 366:
            raise ValueError("Choose 1 to 366 days")
        idx = next((j for j, s in enumerate(self.sites) if s["id"] == station), None)
        if idx is None:
            raise ValueError("Station absent from this archive")
        end = self.index(day) + 1
        start = max(0, end - days)
        return {
            "station": self.sites[idx],
            "clock": self.info,
            "first": date.fromordinal(self.first.toordinal() + start).isoformat(),
            "last": day.isoformat(),
            "days": end - start,
            "series": {k: vector(a[start:end, idx]) for k, a in self.arrays.items()},
        }


def archive(target: str, meta: dict, daily: dict, quality: dict, outlook: dict) -> Records:
    if target == "outlook":
        study = meta["outlook"]
        test = study["primary"]
        fields = {("forecast" if k == "estimate" else k): v for k, v in outlook.items()}
        return Records(
            date.fromisoformat(study["first"]),
            study["stations"],
            fields,
            {
                "type": "archive",
                "id": study["id"],
                "scope": study["notice"],
                "unit": "mm",
                "model": "median_model",
                "test": test["test"]["median_model"],
                "interval": test["interval"],
                "wet_interval": test["wet_interval"],
                "brier": test["brier"],
                "start": study["first"],
                "end": study["last"],
            },
        )
    study = meta["daily"]
    accuracy = study["targets"][target]
    selected = accuracy["selected"]
    fields = {
        k.removeprefix(target + "_"): a for k, a in daily.items() if k.startswith(target + "_")
    }
    flag = "hours" if target == "pm25" else "trace"
    fields[flag] = quality[flag]
    return Records(
        date.fromisoformat(meta["first"]),
        study["stations"][target],
        fields,
        {
            "type": "station",
            "id": study["id"],
            "scope": study["scope"],
            "unit": "µg/m³" if target == "pm25" else "mm",
            "model": selected,
            "test": accuracy["test"][selected],
            "persistence": accuracy["test"]["persistence"],
            "interval": accuracy["interval"],
            "wet_interval": accuracy.get("wet_interval"),
            "start": study["boundary_dates"][-1],
            "end": meta["last"],
        },
    )


def estimate(
    records: Records, day: date, points: np.ndarray, spatial: dict, method: str
) -> tuple[dict, dict]:
    """Use only the observed values of this day. Suppress extrapolated values."""
    row = records.arrays["observed"][records.index(day)]
    here = np.array([s["point"] for s in records.sites])
    km = np.column_stack(PROJECT.transform(here[:, 0], here[:, 1])) / 1000
    valid = np.isfinite(row)
    option = spatial["selected"] if method == "selected" else method
    summary = {
        "method": option,
        "selected": spatial["selected"],
        "id": spatial["id"],
        "inside_test": spatial["inside"][option],
        "diagnostic_p": spatial["diagnostic"]["one_sided_p"],
        "notice": spatial["notice"],
    }
    value = np.full(len(points), np.nan)
    nearest = np.full_like(value, np.nan)
    neighbours = np.zeros_like(value)
    if valid.any():
        active = km[valid]
        ok, nearest, neighbours = support(active, points)
        if ok.any():
            matrix, _ = weights(active, points[ok], option, Variogram(**spatial["model"]))
            value[ok] = np.einsum("ij,j->i", matrix, row[valid])
    return {"pm25": value, "nearest_km": nearest, "within_25_km": neighbours}, summary
