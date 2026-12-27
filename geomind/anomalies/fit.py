"""Chronologically separated training and out-of-period scoring of completed quarters."""

from datetime import date
from importlib.metadata import version
from pathlib import Path
from time import perf_counter

import numpy as np
import psutil
import torch
from threadpoolctl import threadpool_limits

from geomind.anomalies.detectors import PARAMETERS, run, train
from geomind.anomalies.signals import Season, Signals, clock
from geomind.config import Settings
from geomind.geospatial.statistics import weights
from geomind.io import checksum, fingerprint, staged, write_json
from geomind.lake.panel import Panel

K = 5
BOUNDARIES = (
    date(2024, 3, 1),
    date(2024, 5, 1),
    date(2024, 5, 17),
    date(2024, 6, 1),
    date(2024, 7, 1),
)


def indices(panel: Panel) -> list[int]:
    cuts = [panel.offset(d) for d in BOUNDARIES]
    if (
        panel.study.start != date(2024, 1, 1)
        or panel.study.end != BOUNDARIES[-1]
        or len(panel.zones) != 263
        or not np.all(np.diff(cuts) > 0)
        or cuts[-1] != len(panel.times)
    ):
        raise ValueError("Use the January to June full study with all zones")
    return cuts


def source(panel: Panel) -> dict:
    pkg = Path(__file__).parent
    return {
        "dataset": panel.dataset,
        "zone_ids": panel.zones.zone_id.tolist(),
        "boundaries": [d.isoformat() for d in BOUNDARIES],
        "indices": indices(panel),
        "neighbours": K,
        "versions": {
            k: version(k) for k in ("torch", "numpy", "scipy", "scikit-learn", "safetensors")
        },
        "implementation": {f: checksum(pkg / f) for f in ("signals.py", "detectors.py", "fit.py")},
    }


def prepare(panel: Panel) -> Signals:
    key = clock(panel.times)
    stop = indices(panel)[0]
    ref = Season.fit(panel.counts[:stop], key[:stop])
    w = weights(panel.zones, mode="knn", k=K)
    return Signals.build(panel.counts, key, ref, w)


def fit(cfg: Settings, destination: Path, output: Path) -> dict:
    start = perf_counter()
    panel = Panel.read(cfg)
    info = source(panel)
    root = cfg.home / "gold" / "anomalies"
    first, stop, _, _, end = indices(panel)
    torch.set_num_threads(cfg.threads)
    torch.use_deterministic_algorithms(True)
    print("Computing seasonal and spatial signals", flush=True)
    with threadpool_limits(limits=1, user_api="blas"):
        bank = prepare(panel)
        bench = perf_counter()
        print("Fitting novelty methods and autoencoders", flush=True)
        model, learning = train(bank, first, stop, destination, info)
        inference = perf_counter()
        print("Scoring both calibration periods and June", flush=True)
        raw = run(bank, model, stop, end)
        scored = perf_counter()
    with staged(root / "raw.npy") as temp:
        np.save(temp, raw, allow_pickle=False)
    spec = {
        "source": info,
        "model_id": learning["model_id"],
        "files": {"raw.npy": checksum(root / "raw.npy")},
        "dimensions": list(raw.shape),
    }
    write_json(root / "manifest.json", {**spec, "id": fingerprint(spec)})
    report = {
        **spec,
        **learning,
        "params": PARAMETERS,
        "threads": cfg.threads,
        "preparation_s": bench - start,
        "fit_and_verify_s": inference - bench,
        "score_s": scored - inference,
        "seconds": perf_counter() - start,
        "peak_rss_bytes": getattr(psutil.Process().memory_info(), "peak_wset", None),
    }
    write_json(output, report)
    return {k: v for k, v in report.items() if k != "source"}
