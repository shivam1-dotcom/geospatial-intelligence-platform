"""Verify a recorded full CPU/CUDA comparison. No GPU or model refits are needed."""

import hashlib
import json
import math
from pathlib import Path
from statistics import median

import numpy as np

import pipelines.gpu.trial as trial
from geomind.io import checksum
from pipelines.gpu.compare import MODELS, compare, summary
from pipelines.gpu.kernels import ENGINES, GPU, RADIUS
from pipelines.gpu.sources import SIZES, TEST_SIZE, array_hash, prepare

type RowKey = tuple[str, str, int]
type PairKey = tuple[str, str, str, int]


def check(ok: object, text: str) -> None:
    if not ok:
        raise ValueError(text)


def linux_spec_digest() -> str:
    """The sealed trial sorts Linux Path objects. Use ordinal names even on Windows."""
    folder = Path(trial.__file__).parent
    files = [*folder.glob("*.py"), folder / "requirements.txt", folder / "PROTOCOL.md"]
    records = sorted((f.name, checksum(f)) for f in files)
    return hashlib.sha256(json.dumps(records).encode()).hexdigest()


def verify_table(report: dict) -> dict[RowKey, dict]:
    """Recompute medians and confirm the expected 14 workers and 42 outputs."""
    check(not report["quick"] and report["device_request"] == "cuda", "Use the full CUDA trial")
    check(report["spec"] == linux_spec_digest(), "Benchmark specification changed")
    hw = dict(report["hardware"])
    if hw["nvml"]:
        hw["nvml"] = {k: v for k, v in hw["nvml"].items() if k != "free_bytes"}
    check(
        report["host"] == hashlib.sha256(json.dumps(hw, sort_keys=True).encode()).hexdigest(),
        "Unexpected hardware signature",
    )
    expected = {
        (task, e, n) for task, engines in ENGINES.items() for e in engines for n in SIZES[task]
    }
    rows: dict[RowKey, dict] = {}
    workers: set[tuple[str, str]] = set()
    for worker in report["engines"]:
        task, engine = worker["task"], worker["engine"]
        check((task, engine) not in workers, "Duplicate worker")
        workers.add((task, engine))
        check(worker["status"] == "measured" and not worker["quick"], "Missing measurement")
        check(
            worker["spec"] == report["spec"] and worker["host"] == report["host"], "Worker mismatch"
        )
        device = "cuda" if engine in GPU else "cpu"
        check(worker["device"] == device and (device == "cpu" or worker["cuda"]), "Device mismatch")
        check(worker["wall_seconds"] > 0 and len(worker["rows"]) == 3, "Missing worker output")
        if task == "nearest" and engine in GPU:
            tune = worker["tuning"]
            trials = tune["candidates"]
            check(set(trials) == {"1024", "4096", "8192"}, "Missing tuning runs")
            check(
                all(
                    len(v["samples_ms"]) == 5 and median(v["samples_ms"]) == v["median_ms"]
                    for v in trials.values()
                ),
                "Invalid tuning median",
            )
            check(
                trials[str(tune["selected"])]["median_ms"]
                == min(v["median_ms"] for v in trials.values()),
                "Unexpected batch size",
            )
            check(
                all(v["chunk"] == tune["selected"] for v in worker["rows"]),
                "Tuned batch size was not used",
            )
        for row in worker["rows"]:
            n = row["size"]
            key = task, engine, n
            check(key not in rows and key in expected, "Unexpected row")
            check(
                all(row[k] == worker[k] for k in ("device", "task", "engine", "spec", "host")),
                "Row mismatch",
            )
            check(row["output"] == f"{task}-{engine}-{n}.npz", "Unexpected filename")
            samples = row["measurements_ms"]
            check(
                row["repeats"] == len(samples) == len(row["repeat_checks"]) == 5, "Missing repeats"
            )
            check(
                all(math.isfinite(t) and t >= 0 for s in samples for t in s.values()),
                "Invalid timing",
            )
            check(
                min(s["total"] for s in samples) > 0 and summary(samples) == row["times_ms"],
                "Timing mismatch",
            )
            check(
                row["stable"] == all(t["passed"] for t in row["repeat_checks"]),
                "Invalid repeat checks",
            )
            rows[key] = row
    check(rows.keys() == expected and not report["missing"], "Incomplete measurement grid")
    check(report["tasks"] == list(ENGINES), "Unexpected task order")
    return rows


def verify_pairs(report: dict, rows: dict[RowKey, dict]) -> dict[PairKey, dict]:
    expected = {
        (task, a, b, n)
        for task, engines in ENGINES.items()
        for i, a in enumerate(engines)
        for b in engines[i + 1 :]
        for n in SIZES[task]
    }
    pairs: dict[PairKey, dict] = {}
    for pair in report["comparisons"]:
        t, a, b, n = pair["task"], pair["base"], pair["other"], pair["size"]
        key = t, a, b, n
        check(key in expected and key not in pairs, "Invalid pair")
        x, y = rows[t, a, n], rows[t, b, n]
        check(x["input"] == y["input"] and x["release"] == y["release"], "Unmatched inputs")
        v = pair["consistency"]
        if t in MODELS:
            check(
                x["score_mae"] == v["mae_reference"] and y["score_mae"] == v["mae_trial"],
                "Score mismatch",
            )
            margin = max(0.03, 0.03 * x["score_mae"])
            check(
                0 <= v["prediction_mad"] <= v["max_abs"]
                and v["mae_change"] == y["score_mae"] - x["score_mae"]
                and v["mae_margin"] == (None if t == "ridge" else margin),
                "Error statistics mismatch",
            )
            passed = (
                v["max_abs"] < 0.001
                if t == "ridge"
                else (
                    v["prediction_mad"] <= 0.25 and abs(y["score_mae"] - x["score_mae"]) <= margin
                )
            )
        elif t == "nearest":
            passed = v["different_sites"] == 0 and v["max_abs_m"] < 0.001
        else:
            passed = v["differences"] == v["max_abs"] == 0
        check(
            passed == v["passed"] and pair["eligible"] == (passed and x["stable"] and y["stable"]),
            "Incorrect quality gate",
        )
        if pair["eligible"]:
            first = x["times_ms"]["total"]["median"]
            second = y["times_ms"]["total"]["median"]
            check(
                pair["reference_ms"] == first
                and pair["other_ms"] == second
                and first / second == pair["median_ratio"]
                and pair["faster"]
                == (b if first / second > 1.05 else a if first / second < 1 / 1.05 else "similar"),
                "Invalid timing ratio",
            )
        else:
            check(
                not ({"median_ratio", "faster", "reference_ms", "other_ms"} & pair.keys()),
                "Disqualified comparison has a speed claim",
            )
        pairs[key] = pair
    check(pairs.keys() == expected, "Missing comparisons")
    failures = sum(not p["eligible"] for p in pairs.values())
    check(
        report["failed_checks"] == failures and report["complete"] == (failures == 0),
        "Unexpected completion status",
    )
    return pairs


def reread(rows: dict[RowKey, dict], pairs: dict[PairKey, dict], work: Path) -> dict:
    """Rebuild input arrays and recheck saved outputs in the benchmark's Python environment."""
    from sklearn.neighbors import BallTree

    ties = {}
    for task, engines in ENGINES.items():
        for size in SIZES[task]:
            data = prepare(task, size)
            digest = data.digest()
            if task == "nearest":
                nodes, sites = data.arrays
                d = BallTree(sites, metric="haversine").query(nodes, k=2)[0]
                margin = RADIUS * (d[:, 1] - d[:, 0])
                ties[str(size)] = dict(
                    exact=int(np.sum(margin == 0)),
                    within_mm=int(np.sum(margin <= 0.001)),
                    min_gap_m=float(margin.min()),
                )
            for engine in engines:
                row = rows[task, engine, size]
                check(
                    digest == row["input"] and data.release == row["release"],
                    f"Reconstructed input differs at {task}/{size}",
                )
                with np.load(work / row["output"], allow_pickle=False) as artifact:
                    check(array_hash(artifact["values"]) == row["digest"], "Output digest mismatch")
                    if task in MODELS:
                        labels = artifact["labels"]
                        check(
                            len(labels) == TEST_SIZE and np.array_equal(labels, data.arrays[3]),
                            "Held-out labels differ",
                        )
                        check(
                            float(np.mean(np.abs(labels - artifact["values"]))) == row["score_mae"],
                            "Incorrect MAE",
                        )
            del data
    for (t, a, b, n), pair in pairs.items():
        result = compare(t, rows[t, a, n], rows[t, b, n], work)
        check(result == pair, f"Stored comparison differs for {t}/{a}/{b}/{n}")
    return dict(verified_outputs=len(rows), recomputed_comparisons=len(pairs), nearest_ties=ties)


def audit_bytes(source: bytes, work: Path | None = None) -> dict:
    report = json.loads(source)
    rows = verify_table(report)
    pairs = verify_pairs(report, rows)
    rejected = [
        dict(task=t, base=a, other=b, size=n)
        for (t, a, b, n), p in pairs.items()
        if not p["eligible"]
    ]
    return dict(
        receipt=hashlib.sha256(source).hexdigest(),
        spec=report["spec"],
        host=report["host"],
        engines=len(report["engines"]),
        measurements=len(rows),
        warm_calls=sum(v["repeats"] for v in rows.values()),
        pairs=len(pairs),
        gpu_pairs=sum(b in GPU for _, _, b, _ in pairs),
        ineligible=rejected,
        all_equivalent=not rejected,
        raw_checks=reread(rows, pairs, work) if work else None,
    )


def audit(source: Path, work: Path | None = None) -> dict:
    return audit_bytes(source.read_bytes(), work)
