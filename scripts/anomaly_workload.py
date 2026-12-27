"""Post hoc July workload curve. No operational threshold is adjusted or published here."""

from pathlib import Path

import numpy as np
import pandas as pd
import torch
from threadpoolctl import threadpool_limits

from geomind.anomalies.detectors import Detectors
from geomind.anomalies.fit import indices
from geomind.anomalies.july import budget
from geomind.anomalies.ranks import COLUMNS, calibrate, individual
from geomind.anomalies.signals import Season, Signals, clock
from geomind.anomalies.workload import METHODS, flags, normalize, paired
from geomind.config import NY, Settings
from geomind.geospatial.statistics import weights
from geomind.io import read_json, verify_bundle, write_json
from geomind.lake.panel import Panel


def boundary(values: np.ndarray, n: int) -> dict:
    """Interpolate between the two cutoffs around n, with no arbitrary tie ordering."""
    if values.ndim != 1 or not 1 <= n <= len(values) or not np.isfinite(values).all():
        raise ValueError("Need a feasible workload and finite ranks")
    k = float(np.partition(values, n - 1)[n - 1])
    below = int((values < k).sum())
    equal = int((values == k).sum())
    return {
        "threshold": k,
        "strict": below,
        "inclusive": below + equal,
        "include_ties": (n - below) / equal,
    }


def credit(p: np.ndarray, limits: dict) -> np.ndarray:
    v = limits["threshold"]
    return (p < v).astype(float) + (p == v) * limits["include_ties"]


def score(cfg: Settings) -> dict:
    torch.set_num_threads(cfg.threads)
    sample = Path("data/sample/anomalies")
    later = verify_bundle(sample / "later", ("july.npz",))
    earlier = verify_bundle(sample / "demand", ("signals.npz", "ranks.npz"))
    if earlier["id"] != later["previous"]:
        raise ValueError("Incompatible demonstration")
    report = read_json(Path("reports/anomaly-july.json"))
    if report["archive"] != later:
        raise ValueError("Wrong July archive")
    with np.load(sample / "later" / "july.npz", allow_pickle=False) as data:
        columns = dict(data)
    panel = Panel.read(cfg)
    start, a, b, test, stop = indices(panel)
    root = cfg.home / "gold"
    initial = verify_bundle(root / "anomalies", ("raw.npy",))
    revised = verify_bundle(root / "anomalies-july", ("current.npz",))
    if initial["id"] != earlier["study"] or revised["model"] != later["model"]:
        raise ValueError("Different comparison inputs")
    with np.load(root / "anomalies-july" / "current.npz", allow_pickle=False) as src:
        rules, _, frozen = budget(dict(src), sample / "demand")
    raw = np.load(root / "anomalies" / "raw.npy", mmap_mode="r", allow_pickle=False)
    _, combined, den = calibrate(raw, b - a, test - a)
    dates = pd.date_range("2024-07-01", "2024-08-01", freq="15min", tz=NY, inclusive="left")
    keys = clock(panel.times.append(dates))
    ref = Season.fit(panel.counts[:start], keys[:start])
    y = columns["observed"].astype("f")
    bank = Signals.build(np.vstack([panel.counts, y]), keys, ref, weights(panel.zones, k=5))
    detector = Detectors.restore(Path("models/anomalies"))
    old = columns["winter"]
    volumes = [1000, 1636, 1836, 2422]
    borders: dict = {n: {} for n in volumes}
    for method in METHODS:
        if method in rules:
            center = columns[method]
            natural = rules[method].score(y, center)
            z = normalize(y, center)
        else:
            center = old
            d = den[COLUMNS.index(method)]
            natural = np.rint(columns["tail_" + method].astype(float) * d) / d
            z = bank.z[stop:]
        keep = (abs(z) >= 1.5) & (abs(y - center) >= 4)
        if not np.array_equal(
            flags(natural, y, center, z, frozen[method]), columns["flag_" + method]
        ):
            raise ValueError("Reconstructed review list disagrees with published decision")
        for n in volumes:
            limits = boundary(natural[keep], n)
            if not np.isclose(credit(natural[keep], limits).sum(), n):
                raise ValueError("Interpolation did not conserve workload")
            borders[n][method] = limits

    results = {}
    for label in ("primary", "broad"):
        ok = y >= 8
        if label == "primary":
            ok &= (old >= 8) & (abs(bank.z[stop:]) <= 1)
        choice = np.random.default_rng(42).choice(np.flatnonzero(ok), 2048, replace=False)
        t, j = np.unravel_index(choice, y.shape)
        before = y[t, j]
        m = old[t, j]
        sc = ref.sd[keys[stop + t], j]
        runs = {}
        for name, changed, sign in (
            ("plus_half", np.floor(before * 1.5 + 0.5), 1),
            ("double", 2 * before, 1),
            ("half", np.floor(before * 0.5 + 0.5), -1),
            ("zero", np.zeros_like(before), -1),
        ):
            scores = detector.score(bank.batch(t + stop, j, changed))
            tails = individual(raw[: b - a], combined, j, scores) / den
            hits: dict = {n: {} for n in volumes}
            for method in METHODS:
                if method in rules:
                    mu = columns[method][t, j]
                    p = rules[method].score(changed, mu)
                    direction = normalize(changed, mu)
                else:
                    mu = m
                    p = tails[:, COLUMNS.index(method)]
                    direction = (changed - mu) / sc
                okay = (sign * (changed - mu) >= 4) & (sign * direction >= 1.5)
                if (
                    float((okay & (p <= frozen[method])).mean())
                    != report[label]["trials"][name]["share"][method]
                ):
                    raise ValueError("Perturbation model differs from frozen study")
                for n in volumes:
                    hits[n][method] = okay * credit(p, borders[n][method])
            runs[name] = {
                str(n): {
                    "sensitivity": {k: float(v.mean()) for k, v in group.items()},
                    "conditional_minus_spatial": paired(
                        group["conditional"], group["spatial"], t // 96
                    ),
                    "conditional_minus_ensemble": paired(
                        group["conditional"], group["ensemble"], t // 96
                    ),
                }
                for n, group in hits.items()
            }
        results[label] = runs
    return {
        "archive": later["id"],
        "frozen_checks": "exact natural flags and challenge rates",
        "notice": "Descriptive use of July natural counts after evaluation. Interpolate through tied score groups for equal expected workloads. No changes to published decisions.",
        "budgets": {str(k): v for k, v in borders.items()},
        **results,
    }


if __name__ == "__main__":
    with threadpool_limits(limits=1, user_api="blas"):
        result = score(Settings(profile="full"))
    print(result["primary"]["double"]["1636"])
    write_json(Path("reports/anomaly-workload.json"), result)
