"""Local scoring and issue-time streaming independent of the web server."""

from __future__ import annotations

import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any, cast

from geomind.config import Settings

ROOT = Path(__file__).resolve().parents[1]
STUDY = ROOT / "data" / "sample" / "nyc"


def score_release(
    index: int | None,
    horizon: int,
    zones: list[int] | None,
    model: str = "lightgbm",
) -> dict:
    """Score the published native model, with no access to a local training directory."""
    import numpy as np

    from backend.explain import Explainer
    from backend.snapshot import Snapshot

    study = Snapshot(STUDY)
    i = study.meta["default_index"] if index is None else index
    columns = study.keys(zones)
    study.check(i, horizon)
    expected, lower, upper = study.forecasts.at(i, horizon, model)
    scorer = Explainer(study)
    native = scorer.native(model, horizon)
    design = scorer.design().design(np.full(len(columns), i), np.array(columns), horizon)
    estimates = native.score(design)
    if not np.isfinite(estimates).all() or not np.allclose(
        estimates, expected[columns], rtol=2e-6, atol=1e-6
    ):
        raise ValueError("Recomputed values differ from the published forecast")
    ids = [int(study.ids[j]) for j in columns]
    return {
        "source": "release",
        "dataset": study.meta["dataset"],
        "run": native.run,
        "model": model,
        "artifact_sha256": native.sha256,
        "index": i,
        "horizon": horizon,
        "issue": study.stamp(i),
        "observed_through": study.stamp(i - 1),
        "counts": dict(zip(ids, map(float, estimates), strict=True)),
        "lower": dict(zip(ids, map(float, lower[columns]), strict=True)),
        "upper": dict(zip(ids, map(float, upper[columns]), strict=True)),
    }


def score_fit(
    cfg: Settings, index: int | None, horizon: int, run_id: str | None, zones: list[int] | None
) -> dict:
    from geomind.export_run import predict_issue
    from geomind.lake.clock import bins

    first = len(bins(cfg.study.start, cfg.study.test))
    if index is None:
        index = first + 72
    if index < first or index + horizon // 15 > len(bins(cfg.study.start, cfg.study.end)):
        raise ValueError("Choose a complete held-out window for this profile")
    result = predict_issue(cfg, index, horizon, run_id)
    if zones:
        if len(set(zones)) != len(zones) or not set(zones) <= result["counts"].keys():
            raise ValueError("Unknown or repeated zone ID")
        result["counts"] = {key: result["counts"][key] for key in zones}
    return {**result, "source": "fit", "profile": cfg.profile}


def replay(
    bundle: Path,
    index: int | None,
    steps: int,
    speed: int | None,
    horizon: int,
    model: str | None,
    zones: list[int] | None,
) -> Iterator[dict[str, Any]]:
    """Yield one historical frame per issue, with data available at that issue only."""
    from backend.snapshot import Snapshot
    from geomind.streaming.archive import SPEEDS, Archive, Horizon
    from geomind.streaming.events import WINDOW

    if speed is not None and speed not in SPEEDS:
        raise ValueError("Choose 1, 10, 60 or 360 times historical speed")
    if not 1 <= steps <= 672 or horizon not in (15, 30, 60):
        raise ValueError("Use 1 to 672 issues and a 15, 30 or 60 minute horizon")
    study = Snapshot(bundle)
    start = study.meta["default_index"] if index is None else index
    study.check(start, 15)
    study.check(start + steps - 1, 15)
    selected = study.keys(zones)
    archive = Archive(study)
    origin = time.monotonic()
    for n in range(steps):
        frame = archive.frame(start + n, cast(Horizon, horizon), model)
        if speed is not None and n:
            time.sleep(max(0, origin + n * WINDOW / speed - time.monotonic()))
        row = frame.model_dump(mode="json")
        if zones:
            row["zone_ids"] = [study.ids[j] for j in selected]
            for obj, fields in (
                ("released", ("pickups", "arrivals")),
                ("forecast", ("expected", "lower", "upper")),
            ):
                if row[obj] is not None:
                    for field in fields:
                        row[obj][field] = [row[obj][field][j] for j in selected]
            if row["released"]:
                row["released"]["reviews"] = [
                    r for r in row["released"]["reviews"] if r["zone"] in zones
                ]
        yield row
