"""Publish historical pickup scores and keep controlled perturbations separate."""

from pathlib import Path
from time import perf_counter

import numpy as np
import torch
from threadpoolctl import threadpool_limits

from geomind.anomalies.assessment import evaluate, frequencies
from geomind.anomalies.detectors import FILES, Detectors
from geomind.anomalies.fit import K, indices, prepare, source
from geomind.anomalies.ranks import ALPHA, COLUMNS, FAMILIES, calibrate, individual
from geomind.anomalies.signals import Signals
from geomind.config import Settings
from geomind.geospatial.statistics import weights
from geomind.io import checksum, fingerprint, staged, verify_bundle, write_json
from geomind.lake.panel import Panel


def challenge(
    bank: Signals,
    models: Detectors,
    start: int,
    raw: np.ndarray,
    ref: np.ndarray,
    second: np.ndarray,
    ranks: np.ndarray,
    den: np.ndarray,
    seed: int = 42,
    size: int = 2048,
) -> dict:
    """Hold history and geometry fixed while changing only the current pickup count."""
    y = bank.y[start:]
    center = bank.reference.mean[bank.key[start:]]
    eligible = (center >= 8) & (y >= 8) & (abs(bank.z[start:]) <= 1)
    cells = np.flatnonzero(eligible)
    if not len(cells):
        raise ValueError("No eligible reference cases")
    loc = np.random.default_rng(seed).choice(cells, min(size, len(cells)), replace=False)
    t, j = np.unravel_index(loc, y.shape)
    initial = y[t, j]
    baseline = raw[t, j]
    # Match the in-memory subset against both the disk scores and full calibration.
    direct = models.score(bank.batch(t + start, j))
    difference = abs(baseline - direct)
    if not np.allclose(baseline, direct, rtol=2e-5, atol=1e-6):
        raise ValueError("Counterfactual model replay mismatch")
    if not np.array_equal(individual(ref, second, j, baseline), ranks[t, j]):
        raise ValueError("Counterfactual alignment mismatch")
    mean = center[t, j]
    scale = bank.reference.sd[bank.key[t + start], j]
    tests = {
        "unchanged": initial,
        "plus_half": np.floor(1.5 * initial + 0.5),
        "double": 2 * initial,
        "half": np.floor(0.5 * initial + 0.5),
        "zero": np.zeros_like(initial),
    }
    detail = {}
    for k, row in tests.items():
        if k == "unchanged":
            result = ranks[t, j]
        else:
            scores = models.score(bank.batch(start + t, j, row))
            result = individual(ref, second, j, scores)
        delta = row - mean
        detail[k] = {
            "mean": float(row.mean()),
            "frequency": frequencies(result / den, delta, delta / scale),
        }
    return {
        "eligible": len(cells),
        "n": len(loc),
        "seed": seed,
        "zones": len(np.unique(j)),
        "mean_reference": float(mean.mean()),
        "day_count": len(np.unique(t // 96)),
        "maximum_raw_replay_error": float(difference.max()),
        "natural_rank_alignment": "exact",
        "tests": detail,
        "notice": "Single-cell stress tests on separate copies. Each change leaves all other readings fixed. The results do not estimate precision or recall on real incidents.",
    }


def publish(cfg: Settings, model_dir: Path, target: Path, output: Path) -> dict:
    start = perf_counter()
    root = cfg.home / "gold" / "anomalies"
    study = verify_bundle(root, ("raw.npy",))
    fitted = verify_bundle(model_dir, FILES)
    panel = Panel.read(cfg)
    if (
        study["source"] != source(panel)
        or study["model_id"] != fitted["id"]
        or fitted["source"] != study["source"]
    ):
        raise ValueError("Incompatible anomaly model, software or historical panel")
    _, first, second, test, stop = indices(panel)
    raw = np.load(root / "raw.npy", allow_pickle=False, mmap_mode="r")
    if raw.shape != (stop - first, len(panel.zones), len(COLUMNS) - 1):
        raise ValueError("Unexpected score dimensions")
    torch.set_num_threads(cfg.threads)
    torch.use_deterministic_algorithms(True)
    print("Calibrating detector and composite ranks", flush=True)
    with threadpool_limits(limits=1, user_api="blas"):
        ranks, reference, den = calibrate(raw, second - first, test - first)
        bank = prepare(panel)
        mu = bank.reference.mean[bank.key[test:]]
        ids = panel.zones.zone_id.tolist()
        print("Reconciling review counts and external dates", flush=True)
        result, flags = evaluate(
            panel.times[test:], ids, bank.y[test:], mu, bank.z[test:], ranks, den
        )
        print("Checking isolated counterfactual perturbations", flush=True)
        models = Detectors.restore(model_dir)
        robustness = challenge(
            bank, models, test, raw[test - first :], raw[: second - first], reference, ranks, den
        )
        del models
    w = weights(panel.zones, mode="knn", k=K)
    neighbors = np.argwhere(w > 0)[:, 1].reshape(len(ids), K)
    arrays = {
        **bank.reference.arrays(),
        "key": bank.key[test:].astype("int16"),
        "neighbor_index": neighbors.astype("int16"),
        "direction": flags,
        "cusum": np.maximum(bank.pos[test:], bank.neg[test:]),
    }
    with staged(target / "signals.npz") as tmp:
        np.savez_compressed(tmp, allow_pickle=False, **arrays)
    with staged(target / "ranks.npz") as tmp:
        np.savez_compressed(
            tmp, allow_pickle=False, **{key: ranks[:, :, i] for i, key in enumerate(COLUMNS)}
        )
    meta = {
        "schema": 1,
        "source": study["source"],
        "id_fit": fitted["id"],
        "study": study["id"],
        "first": test,
        "stop": stop,
        "start": panel.times[test].isoformat(),
        "end_exclusive": panel.study.end.isoformat(),
        "notice": "Retrospective pickup review. Rank measures historical rarity. Neither an incident probability nor a measure of unmet requests. Count changes can reflect supply or reporting.",
        "alpha": ALPHA,
        "denominators": den.tolist(),
        "methods": list(COLUMNS),
        "families": [list(group) for group in FAMILIES],
        "reviews": result["reviews"],
        "n": result["n"],
        "episodes": result["episodes"],
        "by_day": result["by_day"],
        "implementation": {
            f: checksum(Path(__file__).parent / f)
            for f in ("publish.py", "assessment.py", "ranks.py")
        },
        "files": {f: checksum(target / f) for f in ("signals.npz", "ranks.npz")},
    }
    write_json(target / "manifest.json", {**meta, "id": fingerprint(meta)})
    verified = verify_bundle(target, ("signals.npz", "ranks.npz"))
    write_json(
        output,
        {
            "release": verified["id"],
            "model": fitted["id"],
            "dataset": panel.dataset,
            "observations": result,
            "challenges": robustness,
            "seconds": perf_counter() - start,
        },
    )
    return {
        "release": verified["id"],
        "total": result["n"],
        "review": result["reviews"]["ensemble"],
        "episodes": result["episodes"],
        "challenge": {
            k: v["frequency"]["ensemble"]["rate"] for k, v in robustness["tests"].items()
        },
    }
