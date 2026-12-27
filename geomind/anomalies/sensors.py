"""Independent anomaly and quality checks for sparse traffic and environmental panels."""

from datetime import date
from pathlib import Path

import numpy as np

from geomind.anomalies.quality import LABELS, Quality, flat_runs
from geomind.anomalies.ranks import ALPHA
from geomind.environment.release import FILES as OBS_FILES
from geomind.environment.release import load_arrays
from geomind.io import checksum, fingerprint, staged, verify_bundle, write_json
from geomind.traffic.features import clock_key, iso_at, load, typical
from geomind.traffic.prepare import BINS, TEST, TRAIN

TARGETS = ("travel", "pm25", "precip_mm")
FILES = tuple(f"{k}.npz" for k in TARGETS)
MINIMUM = 100


def tails(
    reference: np.ndarray,
    actual: np.ndarray,
    mu: np.ndarray,
    statistic: np.ndarray,
    size: float,
    suspect: np.ndarray | None = None,
) -> dict:
    """Compare valid samples separately by sensor. Unknown status always wins over rarity."""
    if (
        reference.ndim != 2
        or actual.ndim != 2
        or reference.shape[1] != actual.shape[1]
        or actual.shape != mu.shape
        or actual.shape != statistic.shape
        or size <= 0
        or (suspect is not None and suspect.shape != actual.shape)
    ):
        raise ValueError("Incompatible observation and calibration matrices")
    state = np.full(actual.shape, int(Quality.OK), dtype=np.int8)
    probability = np.full_like(actual, np.nan, dtype=float)
    support = np.isfinite(reference).sum(axis=0)
    for j in range(actual.shape[1]):
        past = np.sort(reference[np.isfinite(reference[:, j]), j])
        if len(past) < MINIMUM:
            state[:, j] = int(Quality.UNSUPPORTED)
            continue
        probability[:, j] = (len(past) + 1 - np.searchsorted(past, statistic[:, j])) / (
            len(past) + 1
        )
    state[~np.isfinite(mu) | ~np.isfinite(statistic)] = int(Quality.UNSUPPORTED)
    if suspect is not None:
        state[suspect] = int(Quality.REPEATED)
    state[np.isnan(actual)] = int(Quality.MISSING)
    state[np.isinf(actual)] = int(Quality.INVALID)
    probability[state != int(Quality.OK)] = np.nan
    shift = actual - mu
    flag = np.where((probability <= ALPHA) & (np.abs(shift) >= size), np.sign(shift), 0).astype(
        "int8"
    )
    return {
        "direction": flag,
        "reference": mu,
        "observed": actual,
        "quality": state,
        "support": support,
        "tail": probability,
    }


def traffic(home: Path, root: Path) -> tuple[dict, dict]:
    x, links, source = load(home / "gold" / "traffic")
    study = verify_bundle(root, ("links.json", "recorders.json", "replay.npz"))
    if study["source"] != source["id"]:
        raise ValueError("Traffic replay and panel differ")
    season, mad = typical(x.seconds, TRAIN)
    keys = clock_key(BINS)
    center = season[keys]
    z = (x.seconds - center) / np.maximum(15, np.maximum(mad[keys], 0.1 * center))
    suspect = flat_runs(x.speed, x.seconds)
    calibration = slice(TRAIN, TEST)
    earlier = np.where(suspect[calibration], np.nan, abs(z[calibration]))
    values = tails(earlier, x.seconds[TEST:], center[TEST:], abs(z[TEST:]), 30, suspect[TEST:])
    archive = load_arrays(root / "replay.npz")
    if not np.allclose(z[TEST:], archive["z"], rtol=1e-5, atol=1e-5, equal_nan=True):
        raise ValueError("Robust traffic comparison differs from the traffic release")
    code = study["primary"]
    values.update(
        {
            "speed": x.speed[TEST:],
            "samples": x.n[TEST:],
            "z": z[TEST:],
            "forecast": archive["pred_" + code],
        }
    )
    meta = {
        "id": study["id"],
        "start": iso_at(TEST),
        "interval": 15,
        "unit": "s",
        "model": code,
        "threshold": 30,
        "source": study["credit"]["name"],
        "columns": [str(v["id"]) for v in links],
        "calibration": "June 1–14, 2024 · absolute robust deviation from the May link and clock median",
        "notice": "An exact pair repeated for eight quarters deserves a check. Rounding and unchanged traffic can also produce runs. The archive contains no confirmed equipment status or arrival time.",
    }
    return values, meta


def measurement(root: Path, target: str) -> tuple[dict, dict]:
    if target not in ("pm25", "precip_mm"):
        raise ValueError("Unknown daily measurement")
    info = verify_bundle(root, OBS_FILES)
    meta = info["daily"]
    original = load_arrays(root / "daily.npz")
    data = original[target + "_observed"]
    first = meta["boundary_dates"][-1]
    t = (date.fromisoformat(first) - date.fromisoformat(info["first"])).days
    base = data[:t]
    center = np.array(
        [np.median(col[np.isfinite(col)]) if np.isfinite(col).any() else np.nan for col in base.T]
    )

    def transform(x: np.ndarray) -> np.ndarray:
        return np.sign(x) * np.log1p(np.abs(x))

    score = abs(transform(data) - transform(center))
    air = target == "pm25"
    threshold = 5 if air else 10
    values = tails(
        score[:t], data[t:], np.broadcast_to(center, data[t:].shape), score[t:], threshold
    )
    values.update({key: original[target + "_" + key][t:] for key in ("forecast", "lower", "upper")})
    flag = "hours" if air else "trace"
    values[flag] = load_arrays(root / "quality.npz")[flag][t:]
    meta_out = {
        "id": info["id"],
        "start": first,
        "interval": 1440,
        "unit": "µg/m³" if air else "mm",
        "threshold": threshold,
        "source": "US EPA AQS" if air else "NOAA NCEI GHCN-Daily",
        "columns": [s["id"] for s in meta["stations"][target]],
        "model": meta["targets"][target]["selected"],
        "calibration": "January 2023 to June 2024 · absolute signed-log departure from the station median",
        "notice": "Historical local monitor days. No regulatory or individual health interpretation."
        if air
        else "Historical gauge totals, including frozen water equivalent. Reporting clocks vary. No hazard threshold.",
    }
    return values, meta_out


def summarize(arrays: dict) -> dict:
    q = arrays["quality"]
    v = arrays["direction"]
    n = arrays["support"]
    count = int((q == int(Quality.OK)).sum())
    if np.any((q != int(Quality.OK)) & (v != 0)) or np.isfinite(arrays["tail"]).sum() != count:
        raise ValueError("Unscored observation assigned an anomaly")
    return {
        "sites": q.shape[1],
        "steps": len(q),
        "cells": int(q.size),
        "up": int((v > 0).sum()),
        "down": int((v < 0).sum()),
        "quality": {k.name.lower(): int((q == int(k)).sum()) for k in Quality},
        "limited_sites": int((n < MINIMUM).sum()),
        "minimum_history": int(n.min()),
        "median_history": float(np.median(n)),
        "review_rate": float(np.count_nonzero(v) / count) if count else None,
    }


def publish(home: Path, roads: Path, stations: Path, target: Path, report: Path) -> dict:
    layers = {}
    for layer in TARGETS:
        values, metadata = (
            traffic(home, roads) if layer == "travel" else measurement(stations, layer)
        )
        layers[layer] = {**metadata, **summarize(values)}
        with staged(target / f"{layer}.npz") as tmp:
            np.savez_compressed(tmp, **values, allow_pickle=False)
    summary = {
        "schema": 1,
        "alpha": ALPHA,
        "minimum": MINIMUM,
        "labels": {str(int(k)): v for k, v in LABELS.items()},
        "layers": layers,
        "files": {f: checksum(target / f) for f in FILES},
    }
    write_json(target / "manifest.json", {**summary, "id": fingerprint(summary)})
    published = verify_bundle(target, FILES)
    result = {
        "id": published["id"],
        "layers": {k: {a: b for a, b in v.items() if a != "columns"} for k, v in layers.items()},
    }
    write_json(report, result)
    return result
