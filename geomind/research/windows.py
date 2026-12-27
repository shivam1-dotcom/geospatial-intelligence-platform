"""Time-major neural examples. Keep the target reader out of the prediction path."""

from dataclasses import dataclass
from typing import Literal

import holidays
import numpy as np
import pandas as pd

from geomind.config import HORIZONS
from geomind.lake.panel import Panel
from geomind.research.graph import regime

LENGTH = 8
HORIZON_BINS = np.array(HORIZONS, dtype=np.int64) // 15
Split = Literal["train", "validation", "calibration", "test"]


@dataclass(frozen=True)
class Batch:
    history: np.ndarray  # [batch, nodes, 8 time steps, 4 channels]
    context: np.ndarray  # [batch, nodes, covariates]
    prior: np.ndarray  # [batch, nodes, 3 horizons]
    band: np.ndarray  # [batch]


def offset(times: pd.DatetimeIndex, days: int) -> np.ndarray:
    wall = times.tz_localize(None)
    unique = ~wall.duplicated(keep=False)
    mapping = pd.Series(np.arange(len(wall))[unique], index=wall[unique])
    # Use elapsed-day lag only if the corresponding civil time was skipped or duplicated.
    loc = mapping.reindex(wall - pd.Timedelta(days=days), fill_value=-1).to_numpy()
    return np.where(loc < 0, np.arange(len(times)) - days * 96, loc)


class Windows:
    """Causal encoder and separate forward-count labels on a complete study panel."""

    def __init__(self, panel: Panel, weather: pd.DataFrame | None = None):
        self.p = panel
        self.lag = panel.study.availability_lag_bins
        self.node_count = len(panel.zones)
        times = panel.times
        self.bands = regime(times)
        self.day = offset(times, 1)
        self.week = offset(times, 7)
        self.complete = np.isfinite(panel.counts).all(axis=1) & np.isfinite(panel.arrivals).all(
            axis=1
        )
        angle = 2 * np.pi * (times.hour * 60 + times.minute) / 1440
        weekday = 2 * np.pi * times.dayofweek / 7
        calendar = holidays.US(years=set(times.year))
        self.calendar = np.column_stack(
            [
                np.sin(angle),
                np.cos(angle),
                np.sin(weekday),
                np.cos(weekday),
                times.dayofweek >= 5,
                [d in calendar for d in times.date],
            ]
        ).astype("f")
        if weather is not None:
            columns = [
                "lag_weather_" + field
                for field in (
                    "temperature_2m",
                    "relative_humidity_2m",
                    "rain",
                    "snowfall",
                    "wind_speed_10m",
                    "weather_code",
                )
            ]
            if (
                not weather.index.equals(times)
                or not np.isfinite(weather[columns].to_numpy()).all()
            ):
                raise ValueError("Unaligned weather data")
            # Physical scales are fixed independently of validation/test data.
            cov = weather[columns].to_numpy("f").copy()
            cov[:, 2:4] = np.log1p(cov[:, 2:4])
            cov /= np.array([30, 100, 2, 2, 50, 100], dtype="f")
            self.calendar = np.concatenate([self.calendar, cov], axis=1)
        self.static = np.column_stack(
            [
                np.log1p(panel.zones.area_km2) / 5,
                (panel.zones.x_m - 585000) / 50000,
                (panel.zones.y_m - 4510000) / 50000,
                panel.zones.zone_id.isin([1, 132, 138]),
            ]
        ).astype("f")
        self.width = self.calendar.shape[1] + self.static.shape[1] + 9

    def times(self, part: Split) -> np.ndarray:
        p = self.p
        train_end = p.offset(p.study.validation)
        val_end = p.offset(p.study.calibration)
        cal_end = p.offset(p.study.test)
        start, end = {
            "train": (7 * 96 + LENGTH + self.lag, train_end),
            "validation": (train_end, val_end),
            "calibration": (val_end, cal_end),
            "test": (cal_end, len(p.times)),
        }[part]
        # All heads share identical issues. Purge windows crossing the next embargo.
        t = np.arange(
            start,
            end - int(HORIZON_BINS[-1]) + 1 - (0 if part == "test" else self.lag),
            dtype=np.int64,
        )
        if not len(t):
            raise ValueError("Insufficient history for split")
        recent = t[:, None] - self.lag + np.arange(-LENGTH, 0)
        ahead = t[:, None] + np.arange(4)
        seasonal = np.arange(-LENGTH, 4)
        days = self.day[t, None] + seasonal
        weeks = self.week[t, None] + seasonal
        eligible = (days[:, 0] >= 0) & (weeks[:, 0] >= 0)
        for dates in (recent, ahead, days, weeks):
            eligible &= self.complete[dates].all(axis=1)
        if not eligible.any():
            raise ValueError("Empty, incomplete time split")
        return t[eligible]

    def inputs(self, t: np.ndarray) -> Batch:
        if (
            t.ndim != 1
            or not len(t)
            or (t < 7 * 96 + LENGTH + self.lag).any()
            or (t >= len(self.p.times)).any()
        ):
            raise ValueError("Invalid issue times")
        past = t[:, None] - self.lag + np.arange(-LENGTH, 0)
        day = self.day[t, None] + np.arange(-LENGTH, 4)
        week = self.week[t, None] + np.arange(-LENGTH, 4)
        if (
            (week < 0).any()
            or (day >= t[:, None] - self.lag).any()
            or (week >= t[:, None] - self.lag).any()
        ):
            raise ValueError("Seasonal data unavailable at issue")
        p = self.p.counts
        d, w = p[day], p[week]
        recent = p[past]
        seq = np.stack([recent, self.p.arrivals[past], d[:, :LENGTH], w[:, :LENGTH]], axis=-1)
        seq = np.ascontiguousarray(np.log1p(seq.transpose(0, 2, 1, 3)), dtype="f")
        day_total = np.cumsum(d[:, LENGTH:], axis=1)[:, HORIZON_BINS - 1].transpose(0, 2, 1)
        week_total = np.cumsum(w[:, LENGTH:], axis=1)[:, HORIZON_BINS - 1].transpose(0, 2, 1)
        persistence = recent[:, -4:].mean(axis=1)[:, :, None] * HORIZON_BINS.astype("f")
        baseline = 0.4 * persistence + 0.2 * day_total + 0.4 * week_total
        cov = np.concatenate(
            [
                np.broadcast_to(
                    self.calendar[t, None, :], (len(t), self.node_count, self.calendar.shape[1])
                ),
                np.broadcast_to(self.static[None], (len(t), *self.static.shape)),
                np.log1p(day_total),
                np.log1p(week_total),
                np.log1p(persistence),
            ],
            axis=2,
        )
        if not np.isfinite(seq).all() or not np.isfinite(cov).all():
            raise ValueError("Missing input history")
        return Batch(seq, cov, baseline, self.bands[t])

    def labels(self, t: np.ndarray) -> np.ndarray:
        if (t < 0).any() or (t + 4 > len(self.p.times)).any():
            raise ValueError("Out-of-range label")
        counts = self.p.counts[t[:, None] + np.arange(4)]
        values = np.cumsum(counts, axis=1)[:, HORIZON_BINS - 1].transpose(0, 2, 1)
        if not np.isfinite(values).all():
            raise ValueError("Missing target")
        return np.ascontiguousarray(values, dtype="f")
