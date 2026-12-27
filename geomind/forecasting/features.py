"""Causal feature contract. Index t is the start of [t,t+h), in UTC quarters."""

from dataclasses import dataclass
from typing import Literal

import holidays
import numpy as np
import pandas as pd
from scipy.signal import lfilter
from scipy.sparse import csr_matrix
from scipy.spatial.distance import cdist

from geomind.geospatial.statistics import weights
from geomind.lake.panel import Panel

VERSION = "causal-v1"
Split = Literal["train", "validation", "calibration", "test"]
BASELINES = ("previous", "day", "week", "average")
SUPPORTED = (15, 30, 60, 180, 1440)


@dataclass(frozen=True)
class Examples:
    t: np.ndarray
    z: np.ndarray
    y: np.ndarray
    x: pd.DataFrame
    baselines: dict[str, np.ndarray]


class Features:
    """Select paired time and zone indices before feature materialization to bound RAM."""

    def __init__(self, panel: Panel, *, spatial: bool = True, neighbors: int = 5):
        self.panel = panel
        self.c = panel.counts
        self.spatial = spatial
        self.lag = panel.study.availability_lag_bins
        self.N = self.c.shape[1]
        times = panel.times
        self.cut = panel.offset(panel.study.validation) - self.lag
        self.weekday = np.asarray(times.dayofweek, dtype=np.int8)
        self.slot = np.asarray(times.hour * 4 + times.minute // 15, dtype=np.int16)
        self.month = np.asarray(times.month, dtype=np.int8)
        calendar = holidays.US(years=set(times.year))
        self.holiday = np.array([d in calendar for d in times.date], dtype=np.int8)
        self.weekend = self.weekday >= 5
        self.peak = ((self.slot >= 28) & (self.slot < 40)) | ((self.slot >= 64) & (self.slot < 80))
        wall = times.tz_localize(None)
        unique = ~wall.duplicated(keep=False)
        pos = pd.Series(np.arange(len(times))[unique], index=wall[unique])
        self.offsets = {
            d: pos.reindex(wall - pd.Timedelta(days=d), fill_value=-1).to_numpy() for d in (1, 7)
        }
        self.valid = np.isfinite(self.c).all(axis=1)
        self.integral = np.vstack(
            (np.zeros((1, self.N), dtype="float64"), np.nancumsum(self.c, axis=0, dtype="float64"))
        )
        self.missing = np.r_[0, np.cumsum(~self.valid)]
        # The panel mask is citywide. Never turn gaps into zero labels.
        alpha = 0.25
        filled = np.nan_to_num(self.c, nan=0.0, copy=True)
        numerator = lfilter(
            np.array([alpha], dtype="f"), np.array([1, alpha - 1], dtype="f"), filled, axis=0
        )
        mass = lfilter([alpha], [1, alpha - 1], self.valid.astype(float))
        self.ema = (numerator / np.maximum(1e-10, mass[:, None])).astype("f")
        if spatial:
            self.neighbor = (csr_matrix(weights(panel.zones, k=neighbors).astype("f")) @ self.c.T).T
        coords = panel.zones[["x_m", "y_m"]].to_numpy()
        hubs = panel.zones.zone_id.isin([132, 138]).to_numpy()
        self.airport = (
            cdist(coords, coords[hubs]).min(axis=1) / 1000 if hubs.any() else np.zeros(self.N)
        )
        self.area = panel.zones.area_km2.to_numpy()
        self.xy = coords / 1000
        self.group = self.weekend.astype(int) * 96 + self.slot
        self._profiles: dict[int, np.ndarray] = {}

    @staticmethod
    def horizon(minutes: int) -> int:
        if minutes not in SUPPORTED:
            raise ValueError(f"Choose a horizon in {SUPPORTED}")
        return minutes // 15

    def bounds(self, split: Split, minutes: int) -> tuple[int, int]:
        """Half-open issue index range. Exclude targets spanning a split or availability embargo."""
        h = self.horizon(minutes)
        p = self.panel
        start, end = {
            "train": (7 * 96 + self.lag, p.offset(p.study.validation)),
            "validation": (p.offset(p.study.validation), p.offset(p.study.calibration)),
            "calibration": (p.offset(p.study.calibration), p.offset(p.study.test)),
            "test": (p.offset(p.study.test), len(p.times)),
        }[split]
        stop = end - h + 1 - (self.lag if split != "test" else 0)
        if start >= stop:
            raise ValueError(f"Insufficient history for {split}")
        return start, stop

    def rows(
        self, split: Split, minutes: int, max_rows: int | None = None, seed: int | None = None
    ) -> tuple[np.ndarray, np.ndarray]:
        start, stop = self.bounds(split, minutes)
        count = (stop - start) * self.N
        if max_rows is not None and max_rows < count:
            rng = np.random.default_rng(self.panel.study.seed if seed is None else seed)
            ix = np.sort(rng.choice(count, size=max_rows, replace=False))
        else:
            ix = np.arange(count, dtype=np.int32)
        t, z = start + ix // self.N, ix % self.N
        h = self.horizon(minutes)
        ok = (self.missing[t + h] == self.missing[t]) & (
            self.missing[t - self.lag] == self.missing[t - self.lag - 4]
        )
        return t[ok], z[ok]

    def target(self, t: np.ndarray, z: np.ndarray, h: int) -> np.ndarray:
        if np.any(t < 0) or np.any(t + h > len(self.c)):
            raise ValueError("Incomplete target window")
        y = self.integral[t + h, z] - self.integral[t, z]
        y[self.missing[t + h] > self.missing[t]] = np.nan
        return y.astype("f")

    def historical(self, h: int) -> np.ndarray:
        """Historical profile fit on completed training outcomes only."""
        if h not in self._profiles:
            t = np.arange(self.cut - h + 1)
            y = self.integral[t + h] - self.integral[t]
            complete = self.missing[t + h] == self.missing[t]
            mean = np.zeros((192, self.N), dtype="float64")
            np.add.at(mean, self.group[t[complete]], y[complete])
            n = np.bincount(self.group[t[complete]], minlength=192)
            self._profiles[h] = (mean / np.maximum(1, n[:, None])).astype("f")
        return self._profiles[h]

    def design(self, t: np.ndarray, z: np.ndarray, minutes: int) -> pd.DataFrame:
        """Predictors read only counts ending at or before the availability cutoff."""
        h = self.horizon(minutes)
        end = t - self.lag
        if (
            len(t) != len(z)
            or (end < 4).any()
            or (t >= len(self.c)).any()
            or (z < 0).any()
            or (z >= self.N).any()
        ):
            raise ValueError("Feature index out of range")
        last = end - 1
        recent = np.column_stack([self.c[last - i, z] for i in range(4)])
        a = 2 * np.pi * self.slot[t] / 96
        b = 2 * np.pi * self.weekday[t] / 7
        d = {
            "zone": self.panel.zones.zone_id.to_numpy()[z],
            "x_km": self.xy[z, 0],
            "y_km": self.xy[z, 1],
            "area_km2": self.area[z],
            "airport_km": self.airport[z],
            "month": self.month[t],
            "weekday": self.weekday[t],
            "slot": self.slot[t],
            "weekend": self.weekend[t],
            "holiday": self.holiday[t],
            "peak": self.peak[t],
            "sin_clock": np.sin(a),
            "cos_clock": np.cos(a),
            "sin_week": np.sin(b),
            "cos_week": np.cos(b),
            "lag15": recent[:, 0],
            "last30": recent[:, :2].sum(axis=1),
            "last60": recent.sum(axis=1),
            "mean60": recent.mean(axis=1),
            "std60": recent.std(axis=1),
            "min60": recent.min(axis=1),
            "max60": recent.max(axis=1),
            "ema": self.ema[last, z],
            "momentum": recent[:, 0] - recent[:, 1],
        }
        for days, name in ((1, "day"), (7, "week")):
            prior = self.offsets[days][t]
            eligible = (prior >= 0) & (prior + h <= end)
            ids = np.maximum(0, np.minimum(prior, len(self.c) - h))
            lagged = self.target(ids, z, h)
            d[name] = np.where(eligible & np.isfinite(lagged), lagged, -1.0)
        if self.spatial:
            d["neighbor_lag"] = self.neighbor[last, z]
            d["neighbor_trend"] = self.neighbor[last, z] - self.neighbor[last - 3, z]
        return pd.DataFrame(d, dtype="float32")

    def examples(self, t: np.ndarray, z: np.ndarray, minutes: int) -> Examples:
        h = self.horizon(minutes)
        x = self.design(t, z, minutes)
        # Previous completed 15 min count times horizon length.
        previous = x.lag15.to_numpy() * h
        day = np.where(x.day < 0, previous, x.day)
        week = np.where(x.week < 0, previous, x.week)
        baselines = {"previous": previous, "day": day, "week": week}
        if len(t) and t.min() >= self.cut:
            baselines["average"] = self.historical(h)[self.group[t], z]
        return Examples(t, z, self.target(t, z, h), x, baselines)
