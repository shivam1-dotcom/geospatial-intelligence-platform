"""Post-deployment monitoring. Delayed labels never re-enter model selection."""

from importlib.metadata import version
from pathlib import Path

import numpy as np
import pandas as pd

from geomind.forecasting.features import Features, Split
from geomind.forecasting.metrics import EDGES, losses
from geomind.forecasting.train import revision
from geomind.io import checksum, write_json
from geomind.lifecycle.drift import INPUTS, REPEATS, SAMPLE, Errors, conditional, movement
from geomind.lifecycle.gates import score_rows
from geomind.lifecycle.serving import Predictor, catalog
from geomind.lifecycle.tracking import configure, experiment


class Window:
    def __init__(self, worker: Predictor, split: Split, threads: int):
        self.worker = worker
        f = worker.f
        t, y, p, _ = score_rows(f, worker.model, worker.minutes, split, threads)
        self.t = t
        self.z = np.arange(len(t)) % f.N
        self.day = np.asarray(f.panel.times.strftime("%Y-%m-%d"))[t]
        self.truth, self.predicted = y, p
        self.airport = np.isin(np.take(worker.ids, self.z), [1, 132, 138])

    def summary(self, mask: np.ndarray) -> dict:
        def stats(keep: np.ndarray) -> dict:
            return losses(self.truth[keep], self.predicted[keep], intervals=self.worker.intervals)

        return dict(
            all=stats(mask),
            airports=stats(mask & self.airport) if (mask & self.airport).any() else None,
        )

    def geography(self, mask: np.ndarray) -> dict:
        """Aggregate each zone on the same issue set as the pooled coverage monitor."""
        zone = self.z[mask]
        count = np.bincount(zone, minlength=self.worker.f.N)
        if not (count > 0).all():
            raise ValueError("Missing zone in deployment window")
        actual = self.truth[mask].astype(float)
        point = self.predicted[mask].astype(float)
        lo, hi = self.worker.intervals.apply(point)

        def mean(values: np.ndarray) -> list[float]:
            total = np.bincount(zone, weights=values, minlength=len(count))
            return (total / count).round(7).tolist()

        return dict(
            zone_ids=self.worker.ids,
            n=count.tolist(),
            forecast=mean(point),
            actual=mean(actual),
            bias=mean(point - actual),
            mae=mean(np.abs(point - actual)),
            coverage=mean((lo <= actual) & (actual <= hi)),
            mean_width=mean(hi - lo),
        )

    def sample(self, mask: np.ndarray, seed: int) -> pd.DataFrame:
        ids = np.flatnonzero(mask)
        if len(ids) > SAMPLE:
            ids = np.sort(np.random.default_rng(seed).choice(ids, SAMPLE, replace=False))
        f = self.worker.f
        x = f.design(self.t[ids], self.z[ids], self.worker.minutes)
        fields = x[list(INPUTS)].copy()
        fields["forecast"] = self.predicted[ids]
        return fields

    def errors(self, mask: np.ndarray) -> Errors:
        return Errors(self.day[mask], self.predicted[mask], self.truth[mask])


def evaluate(worker: Predictor, destination: Path, threads: int = 2) -> dict:
    """Monitor final intervals on the holdout only. May reference bounds are descriptive."""
    destination.mkdir(exist_ok=True, parents=True)
    seed = worker.f.panel.study.seed
    reference = Window(worker, "validation", threads)
    valid = np.ones(len(reference.t), dtype=bool)
    ref_errors = reference.errors(valid)
    reference_sample = reference.sample(valid, seed)
    base = reference.summary(valid)
    ref = base["all"]
    if ref["mae"] != worker.card["validation"]["selection"]["model"]["mae"]:
        raise ValueError("Monitoring reference differs from the selected run")
    current = Window(worker, "test", threads)
    dates = np.unique(current.day).tolist()
    daily = [dict(date=day, **current.summary(current.day == day)) for day in dates]
    periods = []
    for start in range(0, len(dates), 7):
        days = dates[start : start + 7]
        mask = np.isin(current.day, days)
        stats = current.summary(mask)
        sample_seed = seed + start + 1
        drift, raw = movement(reference_sample, current.sample(mask, sample_seed))
        raw.save_json(str(destination / f"{days[0]}.json"))
        change = conditional(ref_errors, current.errors(mask), sample_seed)
        flags = [x["column"] for x in drift["columns"] if x["signal"]]
        checks = dict(
            input=any(k in INPUTS for k in flags),
            forecast="forecast" in flags,
            coverage=stats["all"]["coverage"] < 0.88,
            mae=stats["all"]["mae"] > 1.20 * ref["mae"],
            conditional=change["signal"],
        )
        periods.append(
            dict(
                first=days[0],
                last=days[-1],
                dates=len(days),
                sample_seed=sample_seed,
                **stats,
                distribution=drift,
                geography=current.geography(mask),
                conditional=change,
                alerts=checks,
            )
        )
    return dict(
        id=worker.identifier,
        generation=worker.generation,
        dataset=worker.f.panel.dataset,
        horizon=worker.minutes,
        version=worker.version,
        revision=revision(),
        evidently=version("evidently"),
        scipy=version("scipy"),
        code={name: checksum(Path(__file__).parent / name) for name in ("drift.py", "monitor.py")},
        settings=dict(
            reference_seed=seed,
            sample_limit=SAMPLE,
            statistic="normalized Wasserstein",
            threshold=0.10,
            coverage_min=0.88,
            mae_max=1.20 * ref["mae"],
            band_edges=list(EDGES),
            block_days=2,
            replicates=REPEATS,
            confidence=0.95,
            min_dates=6,
            min_band_count=100,
        ),
        reference=dict(first=reference.day[0], last=reference.day[-1], **base),
        test=current.summary(np.ones(len(current.t), dtype=bool)),
        daily=daily,
        periods=periods,
    )


def monitor(home: Path, f: Features, destination: Path, threads: int = 2) -> dict:
    """Log immutable metrics and raw Evidently snapshots to a new, linked MLflow run."""
    state = catalog(home)
    worker = Predictor(home, f, state)
    receipt = next(r for r in state["versions"] if r["id"] == worker.identifier)
    mlflow = configure(home)
    experiment_id = experiment(home, receipt["name"])
    with mlflow.start_run(
        experiment_id=experiment_id, run_name=f"Monitoring generation {worker.generation}"
    ) as run:
        mlflow.set_tags(
            {
                "release": worker.identifier,
                "training_run": receipt["run_id"],
                "source_revision": revision(),
            }
        )
        result = evaluate(worker, destination, threads)
        result.update(monitoring_run=run.info.run_id, training_run=receipt["run_id"])
        mlflow.log_params(result["settings"])
        for i, period in enumerate(result["periods"]):
            mlflow.log_metrics(
                {
                    "weekly_" + k: period["all"][k]
                    for k in ("coverage", "mae", "rmse", "mean_width", "bias")
                },
                step=i,
            )
            mlflow.log_metrics(
                {"drift_" + k["column"]: k["distance"] for k in period["distribution"]["columns"]},
                step=i,
            )
            mlflow.log_artifact(
                str(destination / (period["first"] + ".json")), artifact_path="evidently"
            )
        if catalog(home)["generation"] != worker.generation:
            raise ValueError(
                "Deployment changed during monitoring. Re-run to publish current results."
            )
        write_json(destination / "monitoring.json", result)
        mlflow.log_artifact(str(destination / "monitoring.json"))
    return result
