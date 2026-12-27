"""Fixed, paired study of the next 15-minute median for each observed DOT link."""

import gc
import platform
from collections.abc import Iterator
from pathlib import Path
from time import perf_counter
from typing import Any

import numpy as np
import sklearn
from sklearn.ensemble import RandomForestRegressor
from sklearn.linear_model import LinearRegression
from threadpoolctl import threadpool_limits

from geomind.config import Settings
from geomind.io import checksum, fingerprint, staged, write_json
from geomind.research.paired import Daily
from geomind.traffic.features import Design, Panel, clock_key, design, iso_at, load, typical
from geomind.traffic.prepare import BINS, TEST, TRAIN
from geomind.traffic.scoring import evaluate

PRIMARY = "xgb_neighbors"
NAMES = ("persistence", "clock", "linear", "forest", "xgb_self", PRIMARY, "lstm", "gcn_lstm")


def fit_tabular(
    p: Panel, d: Design, root: Path, threads: int, cut: int = TRAIN
) -> Iterator[tuple[str, np.ndarray, dict]]:
    import xgboost as xgb

    train = d.valid.copy()
    train[cut:] = False
    y = d.target(p)[train]
    n = len(d.names)
    for name in ("linear", "forest", "xgb_self", PRIMARY):
        start = perf_counter()
        cols = n - 4 if name == "xgb_self" else n
        X = d.tabular[:, :, :cols]
        alg: Any
        if name == "linear":
            alg = LinearRegression(n_jobs=threads)
        elif name == "forest":
            alg = RandomForestRegressor(
                n_estimators=40,
                max_depth=13,
                min_samples_leaf=28,
                max_samples=0.5,
                max_features=0.65,
                random_state=42,
                n_jobs=threads,
            )
        else:
            alg = xgb.XGBRegressor(
                n_estimators=145,
                learning_rate=0.08,
                max_depth=6,
                min_child_weight=18,
                tree_method="hist",
                objective="reg:absoluteerror",
                random_state=42,
                n_jobs=threads,
            )
        alg.fit(X[train], y)
        delta = alg.predict(X.reshape(-1, cols)).reshape(train.shape)
        details = {
            "features": d.names[:cols],
            "train_and_infer_seconds": perf_counter() - start,
            "parameters": {
                k: v for k, v in alg.get_params().items() if v is not None and str(v) != "nan"
            },
        }
        if isinstance(alg, LinearRegression):
            details.update({"coefficients": alg.coef_.tolist(), "intercept": float(alg.intercept_)})
        if isinstance(alg, xgb.XGBRegressor):
            file = root / f"{name}.ubj"
            with staged(file) as tmp:
                alg.save_model(tmp)
            replay = xgb.XGBRegressor(n_jobs=threads)
            replay.load_model(file)
            np.testing.assert_array_equal(
                replay.predict(X.reshape(-1, cols)).reshape(train.shape), delta
            )
            details.update(
                {
                    "version": xgb.__version__,
                    "model": file.name,
                    "sha256": checksum(file),
                    "gain_share": dict(
                        zip(d.names[:cols], alg.feature_importances_.tolist(), strict=True)
                    ),
                }
            )
        del alg
        yield name, d.restore(delta), details


def predictions(
    p: Panel, d: Design, root: Path, threads: int
) -> Iterator[tuple[str, np.ndarray, dict]]:
    yield "persistence", d.previous, {}
    med, _ = typical(p.seconds)
    yield "clock", med[clock_key(BINS)], {}
    yield from fit_tabular(p, d, root, threads)
    gc.collect()
    from geomind.traffic.neural import train

    for name in ("lstm", "gcn_lstm"):
        start = perf_counter()
        file = root / f"{name}.safetensors"
        pred, info = train(p, d, name == "gcn_lstm", file, threads)
        info.update(
            {
                "train_and_infer_seconds": perf_counter() - start,
                "sha256": checksum(file),
                "model": file.name,
            }
        )
        yield name, pred, info


def run(cfg: Settings, output: Path, models: Path) -> dict:
    start = perf_counter()
    root = cfg.home / "gold" / "traffic"
    panel, links, meta = load(root)
    d = design(panel)
    environment = {
        "threads": cfg.threads,
        "python": platform.python_version(),
        "numpy": np.__version__,
        "sklearn": sklearn.__version__,
        "device": "cpu",
        "platform": platform.system(),
    }
    source = Path(__file__).parent
    code = {
        f.name: checksum(f)
        for f in sorted(source.glob("*.py"))
        if f.stem in {"links", "prepare", "features", "study", "neural", "scoring"}
    }
    result: dict[str, Any] = {
        "task": "DOT sensor-link travel time in seconds. Next 15-minute median, immediately preceding quarter observed.",
        "data": meta["id"],
        "code": code,
        "primary": PRIMARY,
        "environment": environment,
        "train": [iso_at(0), iso_at(TRAIN)],
        "calibrate": [iso_at(TRAIN), iso_at(TEST)],
        "test": [iso_at(TEST), iso_at(BINS)],
        "links": [link["id"] for link in links],
        "samples": {
            label: int(d.valid[a:b].sum())
            for label, a, b in [
                ("train", 0, TRAIN),
                ("calibrate", TRAIN, TEST),
                ("test", TEST, BINS),
            ]
        },
        "test_windows": int(d.valid[TEST:].size),
        "test_observed": int(np.isfinite(panel.seconds[TEST:]).sum()),
        "coverage": "90% link-specific calibration absolute-error order statistic. Dependence can invalidate nominal coverage.",
    }
    runs: dict[str, dict] = {}
    stats: dict[str, Daily] = {}
    # Issue when the last reading exists. Missing targets suppress scoring only.
    issued = d.previous[TEST:] > 0
    saved: dict[str, Any] = {"valid": d.valid[TEST:], "issued": issued}
    with threadpool_limits(limits=cfg.threads):
        for name, pred, details in predictions(panel, d, models, cfg.threads):
            metrics, stats[name], width = evaluate(panel.seconds, pred, d.valid)
            runs[name] = {
                "metrics": metrics,
                "estimator": details,
                "radius_seconds": width.tolist(),
            }
            saved[name] = np.where(issued, pred[TEST:], np.nan).astype("f")
            print(
                f"{name}: MAE {metrics['mae_seconds']:.4f}s  coverage {metrics['coverage_90']:.4f}",
                flush=True,
            )
    if tuple(runs) != NAMES:
        raise ValueError("Incomplete traffic experiment")
    comparisons = {
        f"{name}_minus_{base}": stats[name].contrast(stats[base])
        for name, base in (
            [(name, "persistence") for name in NAMES[1:]]
            + [(PRIMARY, "xgb_self"), ("gcn_lstm", "lstm"), ("gcn_lstm", PRIMARY)]
        )
    }
    with staged(root / "forecasts.npz") as tmp:
        np.savez_compressed(tmp, allow_pickle=False, **saved)
    result.update(
        {
            "runs": runs,
            "comparisons": comparisons,
            "forecast_sha256": checksum(root / "forecasts.npz"),
            "seconds": perf_counter() - start,
        }
    )
    result["id"] = fingerprint(
        {"data": meta["id"], "code": code, "predictions": result["forecast_sha256"]}
    )
    write_json(output, result)
    return result
