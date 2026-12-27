"""Verify native XGBoost files, archive the independently fitted horizons and attach evidence."""

import argparse
import shutil
from pathlib import Path

import numpy as np
import xgboost as xgb

from geomind.config import HORIZONS, Settings
from geomind.forecasting.features import Features
from geomind.io import checksum, fingerprint, read_json, staged, write_json
from geomind.lake.panel import Panel


def verify(
    native: Path, design: Features, h: int, t: np.ndarray, p: np.ndarray, threads: int
) -> dict:
    """Recheck all saved outputs in bounded chunks and TreeSHAP additivity on a fixed sample."""
    booster = xgb.Booster(params={"nthread": threads})
    booster.load_model(native)
    booster.set_param({"nthread": threads, "device": "cpu"})
    z = np.arange(p.shape[1])
    observed = 0.0
    for pos in range(0, len(t), 160):
        stamps = t[pos : pos + 160]
        matrix = design.design(np.repeat(stamps, len(z)), np.tile(z, len(stamps)), h)
        fitted = booster.inplace_predict(matrix).reshape(len(stamps), -1)
        observed = max(observed, float(np.max(np.abs(fitted - p[pos : pos + len(stamps)]))))
    if observed > 1e-4:
        raise ValueError("Native booster outputs differ from archived values")
    rng = np.random.default_rng(42)
    rows = np.sort(rng.choice(p.size, min(p.size, 2048), replace=False))
    i, j = np.unravel_index(rows, p.shape)
    sample = design.design(t[i], j, h)
    data = xgb.DMatrix(sample, nthread=threads)
    values = booster.predict(data, pred_contribs=True)
    scores = booster.predict(data, output_margin=True)
    tol = float(np.max(np.abs(values.sum(axis=1) - scores)))
    if tol > 2e-4:
        raise ValueError("Invalid SHAP decomposition")
    return {
        "native_rows": p.size,
        "max_native_delta": observed,
        "explanation_rows": len(rows),
        "max_additive_delta": tol,
        "trees": booster.num_boosted_rounds(),
        "mean_abs_log_contribution": {
            k: float(v)
            for k, v in zip(sample.columns, np.abs(values[:, :-1]).mean(axis=0), strict=True)
        },
    }


def publish(cfg: Settings, bundle: Path, models: Path) -> dict:
    tab = read_json(Path("reports/tabular-full.json"))
    scores = read_json(Path("reports/neural-full.json"))
    meta = read_json(bundle / "snapshot.json")
    reference = read_json(bundle / "forecast.json")
    panel = Panel.read(cfg)
    design = Features(panel)
    if (
        scores["dataset"] != meta["dataset"]
        or panel.dataset != meta["dataset"]
        or reference["id"] != scores["reference"]
        or panel.zones.zone_id.tolist() != meta["zone_ids"]
    ):
        raise ValueError("Research panel and dashboard differ")
    archive = bundle / "replay-xgboost.npz"
    predictions = {}
    horizons = {}
    index = {}
    contributions = {}
    comparison = {}
    revisions = {}
    sources = set()
    durations = []
    for h in HORIZONS:
        key = str(h)
        choices = [
            r
            for r in tab["results"]
            if r["config"]["spec"]["minutes"] == h
            and r["config"]["spec"]["method"] == "xgboost"
            and r["config"]["spec"]["seed"] == 42
            and r["config"]["spec"]["variant"] == "standard"
        ]
        if len(choices) != 1:
            raise ValueError("Expected one standard XGBoost fit per horizon")
        record = choices[0]
        sub = cfg.home / "comparisons" / cfg.profile / record["id"]
        if (
            record["config"]["dataset"] != meta["dataset"]
            or record != read_json(sub / "run.json")
            or any(
                Path(n).name != n or checksum(sub / n) != digest
                for n, digest in record["files"].items()
            )
        ):
            raise ValueError("Mismatched booster run")
        with np.load(sub / "predictions.npz", allow_pickle=False) as saved:
            t = saved["t"]
            if not np.array_equal(
                t, np.arange(meta["test_start"], meta["bins"] + 1 - h // 15)
            ) or not np.array_equal(saved["zone_keys"], np.arange(len(meta["zone_ids"]))):
                raise ValueError("Booster issue or zone alignment failed")
            p = saved["prediction"]
        if (
            p.shape != (len(t), len(meta["zone_ids"]))
            or not np.isfinite(p).all()
            or (p < 0).any()
            or p.size != record["test"]["n"]
        ):
            raise ValueError("Invalid prediction matrix")
        contributions[key] = verify(sub / "xgboost.ubj", design, h, t, p, cfg.threads)
        predictions[key] = p
        horizons[key] = {k: record[k] for k in ("test", "calibration", "validation", "segments")}
        index[key] = record["id"]
        revisions[key] = record["revision"]
        sources.add(record["config"]["source"])
        durations.append(record["seconds"])
        rec = scores["horizons"][key]
        if rec["runs"]["xgboost"]["run"] != record["id"]:
            raise ValueError("Paired scores do not match")
        comparison[key] = {k: rec[k] for k in ("mae", "n", "paired")}
        target = models / key
        target.mkdir(exist_ok=True, parents=True)
        for name in ("xgboost.ubj", "run.json"):
            shutil.copyfile(sub / name, target / name)
        print(h, contributions[key]["max_native_delta"], flush=True)
    if len(sources) != 1:
        raise ValueError("Mixed training implementations")
    with staged(archive) as tmp:
        np.savez_compressed(tmp, **predictions)
    challenge = {
        "name": "xgboost",
        "dataset": meta["dataset"],
        "id": fingerprint(index),
        "members": index,
        "revision": sources.pop(),
        "revisions": revisions,
        "start": meta["test_start"],
        "stop": meta["bins"],
        "file": archive.name,
        "sha256": checksum(archive),
        "duration_s": sum(durations),
        "contributions": contributions,
        "comparisons": comparison,
        "horizons": horizons,
    }
    write_json(bundle / "xgboost.json", challenge)
    return challenge


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, default=Path("data/sample/nyc"))
    parser.add_argument("--models", type=Path, default=Path("models/nyc/xgboost"))
    args = parser.parse_args()
    print(publish(Settings(profile="full"), args.bundle, args.models)["id"])
