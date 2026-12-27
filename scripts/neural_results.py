"""Recompute aligned out-of-sample errors without loading PyTorch or refitting."""

import argparse
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

from geomind.config import HORIZONS, Settings
from geomind.forecasting.metrics import Intervals, losses
from geomind.forecasting.train import latest
from geomind.io import checksum, read_json, write_json
from geomind.lake.panel import Panel
from geomind.research.graph import read
from geomind.research.paired import Daily, daily, pool, residual_moran


def name(options: dict) -> str:
    key = options["model"]
    if key == "stgcn":
        key += "_graph" if options["connected"] else "_identity"
    if options["weather"]:
        key += "_weather"
    return key


def compute(cfg: Settings, study: Path, tabular: bool = False) -> dict:
    manifest = read_json(study)
    root = study.parent
    graph, info = read(cfg)
    panel = Panel.read(cfg)
    if manifest["dataset"] != panel.dataset or len(manifest["runs"]) != manifest["planned"]:
        raise ValueError("Complete the study and use the same panel")
    ref, main = latest(cfg)
    with np.load(root / manifest["runs"][0]["id"] / "predictions.npz") as data:
        t = data["t"].copy()
    dates = panel.times[t]
    if dates[0].date() != panel.study.test or t[-1] + 4 != len(panel.times):
        raise ValueError("Missing boundary predictions")
    results = {}
    rows = []
    for j, h in enumerate(HORIZONS):
        k = str(h)
        y = panel.counts[t[:, None] + np.arange(h // 15)].sum(axis=1)
        groups: dict[str, list[Daily]] = defaultdict(list)
        detail = {}
        with np.load(ref / k / "predictions.npz") as archive:
            # Align single-head published predictions by (issue, zone), not file row.
            rt, rz = archive["t"], archive["z"]
            for model in ("previous", "week", "average", "poisson", "lightgbm"):
                predictions = np.full(y.shape, np.nan, dtype="f")
                loc = np.searchsorted(t, rt)
                ok = np.isin(rt, t)
                predictions[loc[ok], rz[ok]] = archive[model][ok]
                groups[model].append(daily(dates, y, predictions))
                intervals = Intervals(**main["metrics"][k]["calibration"][model])
                detail[model] = {
                    "run": main["id"],
                    "test": losses(y.ravel(), predictions.ravel(), intervals=intervals),
                    "residual": residual_moran(predictions - y, graph.queen),
                }
        for fit in manifest["runs"]:
            m = name(fit["options"])
            sub = root / fit["id"]
            record = read_json(sub / "run.json")
            if (
                record["config"]["graph"] != info["id"]
                or record["config"]["options"] != fit["options"]
            ):
                raise ValueError("Run specification mismatch")
            path = sub / "predictions.npz"
            if checksum(path) != record["files"][path.name]:
                raise ValueError("Invalid prediction artifact")
            with np.load(path) as archive:
                if not np.array_equal(t, archive["t"]):
                    raise ValueError("Mismatched issue sets")
                p = archive["prediction"][:, :, j]
            day = daily(dates, y, p)
            groups[m].append(day)
            meta = record["horizons"][k]
            if abs(day.mae - meta["test"]["mae"]) > 1e-6:
                raise ValueError("Score disagrees with archive")
            rows.append(
                {
                    "model": m,
                    "run": fit["id"],
                    "horizon": h,
                    "seed": fit["options"]["seed"],
                    "selected_epoch": record["learning"]["selected_epoch"],
                    "seconds": record["duration_s"],
                    "validation_mae": meta["validation"]["mae"],
                    **meta["test"],
                }
            )
            detail[m + "_" + str(fit["options"]["seed"])] = {
                "run": fit["id"],
                "residual": residual_moran(p - y, graph.queen),
                "validation": meta["validation"],
                "test": meta["test"],
                "edge_mix": record["edge_mix"],
            }
        if tabular and (h == 60 or cfg.profile == "full"):
            report = read_json(Path("reports") / f"tabular-{cfg.profile}.json")
            for record in report["results"]:
                spec = record["config"]["spec"]
                if (
                    spec["minutes"] != h
                    or spec["method"] != "xgboost"
                    or spec["variant"] != "standard"
                    or spec["seed"] != 42
                ):
                    continue
                path = cfg.home / "comparisons" / cfg.profile / record["id"] / "predictions.npz"
                if (
                    record["config"]["dataset"] != panel.dataset
                    or checksum(path) != record["files"][path.name]
                ):
                    raise ValueError("Tabular artifact mismatch")
                with np.load(path) as archive:
                    rt = archive["t"]
                    if not np.array_equal(rt[: len(t)], t) or not np.array_equal(
                        archive["zone_keys"], np.arange(len(graph.ids))
                    ):
                        raise ValueError("Align boosting and graph windows before comparison")
                    p = archive["prediction"][: len(t)]
                groups["xgboost"].append(daily(dates, y, p))
                detail["xgboost"] = {
                    "run": record["id"],
                    "test": losses(
                        y.ravel(), p.ravel(), intervals=Intervals(**record["calibration"])
                    ),
                    "residual": residual_moran(p - y, graph.queen),
                }
            if len(groups["xgboost"]) != 1:
                raise ValueError("Complete the tabular study before adding paired XGBoost scores")
        avg = {key: pool(group) for key, group in groups.items()}
        comparisons = [
            ("stgcn_graph", "lightgbm"),
            ("stgcn_graph", "week"),
            ("stgcn_graph", "stgcn_identity"),
            ("stgcn_graph_weather", "stgcn_identity_weather"),
            ("stgcn_graph_weather", "stgcn_graph"),
            ("stgcn_identity_weather", "stgcn_identity"),
            ("stgcn_graph", "gru"),
            ("stgcn_graph", "tcn"),
        ]
        if "xgboost" in avg:
            comparisons.extend([("stgcn_graph", "xgboost"), ("xgboost", "lightgbm")])
        results[k] = {
            "n": int(y.size),
            "mae": {key: v.mae for key, v in avg.items()},
            "paired": {a + " minus " + b: avg[a].contrast(avg[b]) for a, b in comparisons},
            "daily": {key: v.record() for key, v in avg.items()},
            "runs": detail,
        }
    out = {
        "dataset": panel.dataset,
        "profile": cfg.profile,
        "reference": main["id"],
        "graph": info["id"],
        "issue_start": dates[0].isoformat(),
        "issue_end": dates[-1].isoformat(),
        "issues": len(t),
        "zones": len(graph.ids),
        "manifest": manifest,
        "horizons": results,
    }
    target = Path("reports") / ("neural-" + cfg.profile)
    write_json(target.with_suffix(".json"), out)
    pd.DataFrame(rows).to_csv(target.with_suffix(".csv"), index=False, lineterminator="\n")
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=("full", "dev"), default="full")
    parser.add_argument(
        "--tabular", action="store_true", help="Also align the completed XGBoost study"
    )
    args = parser.parse_args()
    cfg = Settings(profile=args.profile)
    result = compute(cfg, cfg.home / "research" / cfg.profile / "study.json", args.tabular)
    print(result["horizons"]["60"]["mae"])
