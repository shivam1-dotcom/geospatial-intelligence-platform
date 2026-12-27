"""Estimate a closed quarter from earlier pickups and other locations in that quarter."""

from dataclasses import dataclass
from datetime import date
from pathlib import Path
from time import perf_counter

import holidays
import lightgbm as lgb
import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

from geomind.anomalies.signals import check_counts
from geomind.config import NY, Settings
from geomind.geospatial.statistics import weights
from geomind.ingestion.registry import receipt
from geomind.ingestion.tlc import trip_source
from geomind.io import checksum, fingerprint, read_json, staged, write_json
from geomind.lake.panel import Panel
from geomind.lake.session import database, sql_path
from geomind.lake.silver import clean_month, silver_path

MONTH = "2024-07"
SHIFTS = np.array([7, 14, 21, 28])
PARAMS = {
    "objective": "poisson",
    "learning_rate": 0.07,
    "num_leaves": 31,
    "min_data_in_leaf": 100,
    "lambda_l2": 1.0,
    "deterministic": True,
    "force_col_wise": True,
    "seed": 42,
    "verbosity": -1,
}
ROUNDS = 160
FILES = ("current.npz",)


def july(cfg: Settings, ids: np.ndarray) -> tuple[pd.DatetimeIndex, np.ndarray, dict]:
    """Aggregate a separate partition without touching the six-month benchmark."""
    audit = clean_month(cfg, MONTH)
    meta = read_json(receipt(cfg.home, trip_source(MONTH)))
    if meta["sha256"] != audit["input"]:
        raise ValueError("July acquisition and approved partition differ")
    times = pd.date_range("2024-07-01", "2024-08-01", tz=NY, freq="15min", inclusive="left")
    with database(cfg) as con:
        rows = con.execute(f"""
            SELECT time_bucket(INTERVAL '15 minutes', pickup_utc) AS stamp,
              origin AS zone_id, count(*) AS n FROM
              read_parquet({sql_path(silver_path(cfg.home, MONTH))},hive_partitioning=false)
              GROUP BY 1,2
        """).df()
    a = times.tz_convert("UTC").tz_localize(None).get_indexer(rows.stamp)
    b = pd.Index(ids).get_indexer(rows.zone_id)
    if np.any(a < 0) or np.any(b < 0) or rows.duplicated(["stamp", "zone_id"]).any():
        raise ValueError("Mismatched July key or time")
    counts = np.zeros((len(times), len(ids)), dtype=int)
    counts[a, b] = rows.n
    if counts.sum() != audit["accepted"] or (counts.sum(1) == 0).any():
        raise ValueError("Uncovered quarter or missing pickups in July")
    return (
        times,
        counts.astype("f"),
        {
            "receipt": meta,
            "audit": audit,
            "quarters": len(times),
            "zones": len(ids),
            "covered": int(counts.size),
            "zeros": int((counts == 0).sum()),
        },
    )


def lag_grid(times: pd.DatetimeIndex) -> tuple[np.ndarray, np.ndarray]:
    wall = times.tz_convert(NY).tz_localize(None)
    if not wall.is_unique or not wall.is_monotonic_increasing:
        raise ValueError("This study needs unique, ordered wall timestamps")
    refs = np.column_stack(
        [
            wall.get_indexer(wall - pd.Timedelta(days=int(d), minutes=int(-m * 15)))
            for d in SHIFTS
            for m in (-1, 0, 1)
        ]
    )
    prev = wall.get_indexer(wall - pd.Timedelta(days=1))
    if np.any(refs >= np.arange(len(wall))[:, None]) or np.any(prev >= np.arange(len(wall))):
        raise ValueError("Future calendar reference")
    return refs, prev


@dataclass(frozen=True)
class Context:
    y: np.ndarray
    total: np.ndarray
    weekly: np.ndarray
    yesterday: np.ndarray
    calendar: np.ndarray
    geography: np.ndarray
    nearby: np.ndarray

    @classmethod
    def build(
        cls, times: pd.DatetimeIndex, y: np.ndarray, xy: np.ndarray, nearby: np.ndarray
    ) -> "Context":
        check_counts(y)
        if (
            y.shape != (len(times), len(xy))
            or xy.shape[1] != 2
            or nearby.shape[0] != len(xy)
            or nearby.ndim != 2
            or nearby.shape[1] < 1
            or (nearby == np.arange(len(xy))[:, None]).any()
            or np.any(nearby < 0)
            or np.any(nearby >= len(xy))
        ):
            raise ValueError("Invalid reference locations")
        week, previous = lag_grid(times)
        local = times.tz_convert(NY)
        dates = holidays.US(years=list(np.unique(local.year)))
        angle = 2 * np.pi * (local.hour * 60 + local.minute) / 1440
        calendar = np.column_stack(
            [local.dayofweek, np.cos(angle), np.sin(angle), [d in dates for d in local.date]]
        ).astype("f")
        return cls(y, y.sum(axis=1, dtype=float), week, previous, calendar, xy, nearby)

    def design(self, t: np.ndarray, j: np.ndarray) -> dict[str, np.ndarray]:
        if (
            t.shape != j.shape
            or t.ndim != 1
            or t.min() < 28 * 96 + 1
            or t.max() >= len(self.y)
            or j.min() < 0
            or j.max() >= self.y.shape[1]
        ):
            raise ValueError("Insufficient closed quarters")
        y = self.y
        prior = self.weekly[t]
        past = y[np.maximum(prior, 0), j[:, None]]
        past[prior < 0] = np.nan
        if np.any(np.isfinite(past).sum(1) < 6):
            raise ValueError("Insufficient same-weekday history")
        avg = np.nanmean(past, axis=1)
        prev = self.y[np.maximum(self.yesterday[t], 0), j]
        prev[self.yesterday[t] < 0] = np.nan
        nearest = self.nearby[j]
        other = y[t[:, None], nearest].sum(axis=1)
        previous_net = y[t[:, None] - 1, nearest].sum(axis=1)
        day, c, s, holiday = self.calendar[t].T
        recent = y[t[:, None] - np.arange(1, 13), j[:, None]]
        return {
            "zone": j,
            "east": self.geography[j, 0],
            "north": self.geography[j, 1],
            "dow": day,
            "cos": c,
            "sin": s,
            "holiday": holiday,
            "last": recent[:, 0],
            "lag2": recent[:, 1],
            "lag4": recent[:, 3],
            "prior_hour": recent[:, :4].mean(axis=1),
            "prior_three_hours": recent.mean(axis=1),
            "prior_sd": recent.std(axis=1),
            "prior_day": prev,
            "prior_week": past[:, 1],
            "same_weekday": avg,
            "seasonal_sd": np.nanstd(past, axis=1),
            "nearby": other,
            "previous_nearby": previous_net,
            "elsewhere": self.total[t] - y[t, j],
            "previous_city": self.total[t - 1],
        }


def matrix(design: dict[str, np.ndarray]) -> np.ndarray:
    return np.column_stack(list(design.values())).astype("f")


def train(context: Context, start: int, stop: int, root: Path, threads: int) -> dict:
    n = context.y.shape[1]
    ids = np.random.default_rng(42).choice((stop - start) * n, 400_000, replace=False)
    t, j = np.divmod(ids, n)
    t += start
    features = context.design(t, j)
    x = matrix(features)
    data = lgb.Dataset(
        x, label=context.y[t, j], feature_name=list(features), categorical_feature=["zone", "dow"]
    )
    params = {**PARAMS, "num_threads": threads}
    booster = lgb.train(params, data, num_boost_round=ROUNDS)
    path = root / "lightgbm.txt"
    with staged(path) as tmp:
        booster.save_model(str(tmp))
    original = booster.predict(x[:1000], num_threads=threads)
    loaded = lgb.Booster(model_file=str(path))
    if not np.array_equal(original, loaded.predict(x[:1000], num_threads=threads)):
        raise ValueError("Conditional model reload mismatch")
    return {
        "params": params,
        "rounds": ROUNDS,
        "sample": len(ids),
        "features": list(features),
        "gain": dict(zip(features, booster.feature_importance("gain").tolist(), strict=True)),
        "training_interval": [start, stop],
        "files": {"lightgbm.txt": checksum(path)},
    }


def predict(
    context: Context, first: int, model: lgb.Booster, threads: int, block: int = 16384
) -> dict:
    n = context.y.shape[1]
    observed = context.y[first:]
    yhat = np.empty(observed.shape, dtype="f")
    rolling = np.empty_like(yhat)
    for begin in range(0, observed.size, block):
        idx = np.arange(begin, min(observed.size, begin + block))
        t, j = np.divmod(idx, n)
        features = context.design(t + first, j)
        if list(features) != model.feature_name():
            raise ValueError("Wrong feature order")
        yhat[t, j] = model.predict(matrix(features), num_threads=threads)
        rolling[t, j] = features["same_weekday"]
    if any(np.any(a < 0) or not np.isfinite(a).all() for a in (rolling, yhat)):
        raise ValueError("Invalid conditional or rolling mean")
    return {"observed": observed.astype("int32"), "rolling": rolling, "conditional": yhat}


def run(cfg: Settings, destination: Path, report: Path) -> dict:
    start = perf_counter()
    panel = Panel.read(cfg)
    ids = panel.zones.zone_id.to_numpy()
    print("Checking the July partition", flush=True)
    dates, readings, qa = july(cfg, ids)
    times = panel.times.append(dates)
    y = np.vstack([panel.counts, readings])
    near = np.argwhere(weights(panel.zones, k=5) > 0)[:, 1].reshape(len(ids), 5)
    context = Context.build(times, y, panel.zones[["x_m", "y_m"]].to_numpy(), near)
    first = panel.offset(date(2024, 6, 1))
    root = cfg.home / "gold" / "anomalies-july"
    print("Fitting March to May", flush=True)
    with threadpool_limits(limits=1, user_api="blas"):
        params = train(context, panel.offset(date(2024, 3, 1)), first, destination, cfg.threads)
        model = {**params, "dataset": panel.dataset, "implementation": checksum(Path(__file__))}
        write_json(destination / "manifest.json", {**model, "id": fingerprint(model)})
        end = perf_counter()
        print("Estimating June and July from independently available features", flush=True)
        estimates = predict(
            context, first, lgb.Booster(model_file=str(destination / "lightgbm.txt")), cfg.threads
        )
    with staged(root / FILES[0]) as temp:
        np.savez_compressed(temp, **estimates, allow_pickle=False)
    summary = {
        "model": fingerprint(model),
        "dataset": panel.dataset,
        "zone_ids": ids.tolist(),
        "july_source": qa["audit"]["input"],
        "test_start": len(panel.counts) - first,
        "first": first,
        "files": {FILES[0]: checksum(root / FILES[0])},
    }
    write_json(root / "manifest.json", {**summary, "id": fingerprint(summary)})
    output = {
        "data": qa,
        "training": model,
        "study": fingerprint(summary),
        "rows": int(estimates["observed"].size),
        "prepare_fit_s": end - start,
        "seconds": perf_counter() - start,
    }
    write_json(report, output)
    return {k: v for k, v in output.items() if k not in ("training", "data")}
