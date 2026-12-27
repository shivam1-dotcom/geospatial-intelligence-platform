"""Fit and evaluate one challenger at a time with a common embargo and saved receipts."""

import gc
import time
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path

import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

from geomind.config import Settings
from geomind.forecasting.features import Features, Split
from geomind.forecasting.metrics import Intervals, losses, slices
from geomind.forecasting.train import revision
from geomind.geospatial.statistics import weights
from geomind.ingestion import weather
from geomind.ingestion.registry import resolve
from geomind.io import checksum, fingerprint, read_json, staged, write_json
from geomind.lake.panel import Panel
from geomind.research.paired import daily, residual_moran
from geomind.research.tabular import Fitted, design, fit


@dataclass(frozen=True)
class Spec:
    method: str
    variant: str = "standard"
    minutes: int = 60
    seed: int = 42
    holdout: str | None = None
    rounds: int = 120
    max_rows: int = 400000

    def __post_init__(self) -> None:
        if self.holdout and self.variant not in ("cold-start", "transfer"):
            raise ValueError("Use a geography-safe feature projection for transfer")
        if self.rounds < 1 or self.max_rows < 100:
            raise ValueError("Require a nonempty training sample")


def rows(f: Features, s: Spec, part: Split) -> tuple[np.ndarray, np.ndarray]:
    if not s.holdout:
        return f.rows(part, s.minutes, s.max_rows if part == "train" else None, s.seed)
    held = f.panel.zones.borough.eq(s.holdout).to_numpy()
    if not held.any() or held.all():
        raise ValueError("Unknown or degenerate spatial holdout")
    use = held if part == "test" else ~held
    ids = np.flatnonzero(use)
    start, stop = f.bounds(part, s.minutes)
    count = (stop - start) * len(ids)
    if part == "train" and s.max_rows < count:
        positions = np.sort(np.random.default_rng(s.seed).choice(count, s.max_rows, replace=False))
    else:
        positions = np.arange(count, dtype=np.int32)
    t = start + positions // len(ids)
    z = ids[positions % len(ids)]
    valid = (f.missing[t + s.minutes // 15] == f.missing[t]) & (
        f.missing[t - f.lag] == f.missing[t - f.lag - 4]
    )
    return t[valid], z[valid]


def collect(
    f: Features, s: Spec, part: Split, model: Fitted, meteo: pd.DataFrame | None
) -> tuple[np.ndarray, ...]:
    t, z = rows(f, s, part)
    p = np.empty(len(t), dtype="f")
    for start in range(0, len(t), 32768):
        idx = slice(start, start + 32768)
        x = design(f.design(t[idx], z[idx], s.minutes), t[idx], s.variant, meteo)
        p[idx] = model.predict(x)
    return t, z, f.target(t, z, s.minutes // 15), p


def run(cfg: Settings, f: Features, s: Spec, force: bool = False) -> dict:
    start = time.perf_counter()
    dependencies = {
        "xgboost": "xgboost",
        "catboost": "catboost",
        "lightgbm": "lightgbm",
        "forest": "scikit-learn",
        "negative-binomial": "scipy",
    }
    code = Path(__file__).parent
    spec = {
        "spec": asdict(s),
        "dataset": f.panel.dataset,
        "threads": cfg.threads,
        "meteo": checksum(resolve(cfg.home, weather.SOURCE)) if s.variant == "weather" else None,
        "package": version(dependencies[s.method]),
        "source": fingerprint(
            [checksum(code / name) for name in ("tabular.py", "paired.py", "benchmark.py")]
            + [
                checksum(code.parent / "forecasting" / name)
                for name in ("features.py", "metrics.py", "models.py")
            ]
            + [checksum(Path(weather.__file__))]
        ),
    }
    run_id = fingerprint(spec)
    home = cfg.home / "comparisons" / cfg.profile / run_id
    record = home / "run.json"
    if record.is_file() and not force:
        old = read_json(record)
        if old["id"] == run_id and all(
            (home / n).is_file() and checksum(home / n) == d for n, d in old["files"].items()
        ):
            return old
    commit = revision()
    meteo = weather.features(cfg, f.panel.times) if s.variant == "weather" else None
    print("Fitting", run_id, s, flush=True)
    t, z = rows(f, s, "train")
    a = f.examples(t, z, s.minutes)
    x = design(a.x, t, s.variant, meteo)
    cols = x.columns.tolist()
    n = len(t)
    train_zones = sorted(f.panel.zones.zone_id.iloc[np.unique(z)].tolist())
    scale = float(np.mean(np.abs(a.baselines["week"] - a.y)))
    tic = time.perf_counter()
    estimator = fit(s.method, x, a.y, s.seed, cfg.threads, s.rounds)
    fit_seconds = time.perf_counter() - tic
    estimator.save(home)
    del a, x, t, z
    gc.collect()
    _, _, y, p = collect(f, s, "validation", estimator, meteo)
    validation = losses(y, p, scale)
    _, _, y, p = collect(f, s, "calibration", estimator, meteo)
    widths = Intervals.fit(y, p)
    del y, p
    t, z, y, p = collect(f, s, "test", estimator, meteo)
    positions = np.unique(z)
    target = f.panel.zones.zone_id.iloc[positions].tolist()
    if s.holdout and set(target).intersection(train_zones):
        raise ValueError("Geographic split failure")
    n_zones = len(positions)
    if not np.array_equal(
        z.reshape(-1, n_zones), np.broadcast_to(positions, (len(t) // n_zones, n_zones))
    ):
        raise ValueError("Unbalanced test panel")
    dates = f.panel.times[t[::n_zones]]
    test = losses(y, p, scale, widths)
    groups = slices(f, t, z, y, p, widths, scale)
    extra = {}
    if s.method == "negative-binomial":
        lo, hi = estimator.estimator.bounds(p)
        extra["parametric_90"] = {
            "coverage": float(((lo <= y) & (y <= hi)).mean()),
            "mean_width": float((hi - lo).mean()),
        }
    if s.method == "lightgbm":
        # TreeSHAP contributions on an evenly spaced, chronological sample of log-mean outputs.
        ix = slice(0, None, max(1, len(t) // 2048))
        sample = design(f.design(t[ix], z[ix], s.minutes), t[ix], s.variant, meteo)
        contrib = estimator.estimator.booster_.predict(
            sample, pred_contrib=True, num_threads=cfg.threads
        )
        if not np.allclose(
            contrib.sum(axis=1),
            estimator.estimator.booster_.predict(sample, raw_score=True, num_threads=cfg.threads),
        ):
            raise ValueError("Failed contribution identity")
        extra["mean_abs_log_contribution"] = {
            k: float(v) for k, v in zip(cols, np.mean(np.abs(contrib[:, :-1]), axis=0), strict=True)
        }
    y2, p2 = y.reshape(-1, n_zones), p.reshape(-1, n_zones)
    by_day = daily(dates, y2, p2)
    residual = residual_moran(p2 - y2, weights(f.panel.zones.iloc[positions], "queen"))
    with staged(home / "predictions.npz") as tmp:
        np.savez_compressed(tmp, t=t[::n_zones], zone_keys=positions, prediction=p2)
    result = {
        "id": run_id,
        "config": spec,
        "revision": commit,
        "created": datetime.now(UTC).isoformat(),
        "features": cols,
        "params": estimator.params,
        "training_examples": n,
        "training_zones": train_zones,
        "test_zones": target,
        "validation": validation,
        "calibration": asdict(widths),
        "test": test,
        "segments": groups,
        "residual": residual,
        "daily": by_day.record(),
        "diagnostics": extra,
        "fit_seconds": round(fit_seconds, 3),
        "seconds": round(time.perf_counter() - start, 3),
        "files": {
            p.name: checksum(p)
            for p in sorted(home.iterdir())
            if p.is_file() and p.name != "run.json"
        },
    }
    write_json(record, result)
    return result


def evaluate(cfg: Settings, specs: list[Spec], output: Path, force: bool = False) -> list[dict]:
    with threadpool_limits(limits=cfg.threads):
        f = Features(Panel.read(cfg))
        rows = []
        for spec in specs:
            result = run(cfg, f, spec, force)
            print(
                result["id"],
                "MAE",
                result["test"]["mae"],
                "duration",
                result["seconds"],
                flush=True,
            )
            rows.append(result)
            write_json(
                output,
                {
                    "dataset": f.panel.dataset,
                    "profile": cfg.profile,
                    "planned": len(specs),
                    "results": rows,
                },
            )
            gc.collect()
    return rows
