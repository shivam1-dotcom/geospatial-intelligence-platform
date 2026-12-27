"""Out-of-period test of contextual residuals against unchanged winter-based detectors."""

from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd
import torch
from threadpoolctl import threadpool_limits

from geomind.anomalies import conditional, detectors
from geomind.anomalies.fit import K, indices, source
from geomind.anomalies.ranks import ALPHA, COLUMNS, calibrate, individual
from geomind.anomalies.signals import Season, Signals, clock
from geomind.anomalies.workload import (
    METHODS,
    Deviance,
    budget_cut,
    flags,
    normalize,
    paired,
    summarize,
)
from geomind.config import NY, Settings
from geomind.geospatial.statistics import weights
from geomind.io import checksum, fingerprint, staged, verify_bundle, write_json
from geomind.lake.panel import Panel

JUNE = 30 * 96
MID = 15 * 96


def budget(training: dict, original: Path) -> tuple[dict, dict, dict]:
    with np.load(original / "signals.npz", allow_pickle=False) as scores:
        count = int(np.count_nonzero(scores["direction"][MID:]))
    train = training["observed"][:JUNE].astype("f")
    rules = {}
    info = {}
    cuts = {"ensemble": ALPHA, "spatial": ALPHA}
    for method in ("rolling", "conditional"):
        mu = training[method][:JUNE]
        detector = Deviance.fit(train[:MID], mu[:MID])
        yref, center = train[MID:], mu[MID:]
        z = normalize(yref, center)
        p = detector.score(yref, center)
        eligible = (abs(z) >= 1.5) & (abs(yref - center) >= 4)
        cut = budget_cut(p, eligible, count)
        signed = flags(p, yref, center, z, cut)
        if np.count_nonzero(signed) > count:
            raise ValueError("Tie handling exceeded the June workload")
        rules[method] = detector
        info[method] = {
            "support": [len(r) for r in detector.sorted_samples],
            "cutoff": cut,
            "limit": count,
            "n": int(np.count_nonzero(signed)),
        }
        cuts[method] = cut
    return rules, info, cuts


def cases(
    bank: Signals,
    start: int,
    columns: dict,
    detector: detectors.Detectors,
    refs: np.ndarray,
    combined: np.ndarray,
    den: np.ndarray,
    rules: dict,
    cuts: dict,
    primary: bool,
    seed: int = 42,
) -> dict:
    y = bank.y[start:]
    mu = columns["winter"]
    known = y >= 8
    if primary:
        known &= (mu >= 8) & (abs(bank.z[start:]) <= 1)
    pool = np.flatnonzero(known)
    if not len(pool):
        raise ValueError("No cases for July challenge")
    draws = np.random.default_rng(seed).choice(pool, min(len(pool), 2048), replace=False)
    t, j = np.unravel_index(draws, y.shape)
    x = y[t, j]
    old = mu[t, j]
    sc = bank.reference.sd[bank.key[t + start], j]
    trials = {}
    for name, changed, sign in (
        ("unchanged", x, 0),
        ("plus_half", np.floor(1.5 * x + 0.5), 1),
        ("double", 2 * x, 1),
        ("half", np.floor(0.5 * x + 0.5), -1),
        ("zero", np.zeros_like(x), -1),
    ):
        batch = bank.batch(t + start, j, changed)
        raw = detector.score(batch)
        probs = individual(refs, combined, j, raw) / den
        outcome = {}
        for method in METHODS:
            if method in rules:
                m = columns[method][t, j]
                p = rules[method].score(changed, m)
                z = normalize(changed, m)
            else:
                m = old
                p = probs[:, COLUMNS.index(method)]
                z = (changed - m) / sc
            chosen = flags(p, changed, m, z, cuts[method])
            if sign == 0 and not np.array_equal(chosen, columns["flag_" + method][t, j]):
                raise ValueError(f"Independent comparison mismatch for {method}")
            outcome[method] = (chosen == sign) if sign else (chosen != 0)
        trials[name] = {
            "share": {k: float(v.mean()) for k, v in outcome.items()},
            "conditional_minus_ensemble": paired(
                outcome["conditional"], outcome["ensemble"], t // 96
            ),
            "conditional_minus_spatial": paired(
                outcome["conditional"], outcome["spatial"], t // 96
            ),
        }
    return {
        "seed": seed,
        "eligible": len(pool),
        "n": len(t),
        "zones": len(np.unique(j)),
        "dates": len(np.unique(t // 96)),
        "unchanged_replay": "exact decisions",
        "trials": trials,
    }


def run(
    cfg: Settings, models: Path, reference: Path, alternative: Path, target: Path, output: Path
) -> dict:
    start = perf_counter()
    panel = Panel.read(cfg)
    full = source(panel)
    history = verify_bundle(reference, ("signals.npz", "ranks.npz"))
    study = cfg.home / "gold" / "anomalies"
    meta = verify_bundle(study, ("raw.npy",))
    root = cfg.home / "gold" / "anomalies-july"
    batch = verify_bundle(root, conditional.FILES)
    model = verify_bundle(alternative, ("lightgbm.txt",))
    old = verify_bundle(models, detectors.FILES)
    if (
        history["source"] != full
        or meta["id"] != history["study"]
        or batch["dataset"] != panel.dataset
        or batch["model"] != model["id"]
        or old["id"] != history["id_fit"]
        or batch["zone_ids"] != full["zone_ids"]
        or model["implementation"] != checksum(Path(conditional.__file__))
    ):
        raise ValueError("Incompatible July comparison assets")
    with np.load(root / conditional.FILES[0], allow_pickle=False) as data:
        archive = dict(data)
    first, a, b, test, stop = indices(panel)
    if not np.array_equal(archive["observed"][:JUNE], panel.counts[test:]):
        raise ValueError("June mismatch")
    rules, calibration, cuts = budget(archive, reference)
    print("Frozen June review budgets", calibration, flush=True)
    times = panel.times.append(
        pd.date_range("2024-07-01", "2024-08-01", freq="15min", inclusive="left", tz=NY)
    )
    y = np.vstack([panel.counts, archive["observed"][JUNE:]]).astype("f")
    k = clock(times)
    ref = Season.fit(y[:first], k[:first])
    torch.set_num_threads(cfg.threads)
    torch.use_deterministic_algorithms(True)
    with threadpool_limits(limits=1, user_api="blas"):
        bank = Signals.build(y, k, ref, weights(panel.zones, k=K))
        learned = detectors.Detectors.restore(models)
        print("Scoring July with the original detectors", flush=True)
        previous = np.load(study / "raw.npy", allow_pickle=False, mmap_mode="r")
        raw = detectors.run(bank, learned, stop, len(y))
        joint = np.concatenate([previous[: test - a], raw])
        del raw
        ranks, combined, den = calibrate(joint, b - a, test - a)
        observations = y[stop:]
        winter = ref.mean[k[stop:]]
        columns = {"winter": winter, "observed": observations.astype("int16")}
        workload = {}
        for method in METHODS:
            if method in rules:
                center = archive[method][JUNE:]
                columns[method] = center
                p = rules[method].score(observations, center)
                z = normalize(observations, center)
            else:
                center = winter
                i = COLUMNS.index(method)
                p = ranks[:, :, i] / den[i]
                z = bank.z[stop:]
            chosen = flags(p, observations, center, z, cuts[method])
            workload[method] = {
                **summarize(chosen),
                "mae": float(np.mean(abs(observations - center))),
            }
            columns["flag_" + method] = chosen
            columns["tail_" + method] = p.astype("f")
        print("Running paired primary and broad challenges", flush=True)
        diagnostics = {
            label: cases(
                bank, stop, columns, learned, previous[: b - a], combined, den, rules, cuts, primary
            )
            for label, primary in (("primary", True), ("broad", False))
        }
    if not np.array_equal(columns["observed"], observations):
        raise ValueError("Count precision lost")
    with staged(target / "july.npz") as tmp:
        np.savez_compressed(tmp, allow_pickle=False, **columns)
    info = {
        "schema": 1,
        "dataset": panel.dataset,
        "july": batch["july_source"],
        "previous": history["id"],
        "model": batch["model"],
        "zone_ids": full["zone_ids"],
        "first": times[stop].isoformat(),
        "steps": len(observations),
        "workload": workload,
        "cutoffs": cuts,
        "calibration": calibration,
        "implementation": {
            f: checksum(Path(__file__).parent / f) for f in ("workload.py", "july.py")
        },
        "notice": "Independent July 2024 review study. Conditional estimates require concurrent readings from other zones. Perturbation tests do not measure real-world incident accuracy.",
        "files": {"july.npz": checksum(target / "july.npz")},
    }
    write_json(target / "manifest.json", {**info, "id": fingerprint(info)})
    meta = verify_bundle(target, ("july.npz",))
    write_json(output, {"archive": meta, **diagnostics, "seconds": perf_counter() - start})
    return {
        "id": meta["id"],
        "workload": {k: v["reviews"] for k, v in workload.items()},
        "primary": {k: v["share"] for k, v in diagnostics["primary"]["trials"].items()},
    }
