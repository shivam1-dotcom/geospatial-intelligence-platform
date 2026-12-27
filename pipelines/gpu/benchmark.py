"""Compare the frozen NYC tasks, using isolated processes with optional CUDA fallback."""

import argparse
import hashlib
import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter


def configure() -> None:
    for name in (
        "OMP_NUM_THREADS",
        "OPENBLAS_NUM_THREADS",
        "MKL_NUM_THREADS",
        "NUMEXPR_NUM_THREADS",
        "POLARS_MAX_THREADS",
    ):
        os.environ[name] = "2"
    os.environ["NVIDIA_TF32_OVERRIDE"] = "0"


def save(path: Path, result: dict) -> None:
    data = json.dumps(result, indent=2, sort_keys=True, allow_nan=False) + "\n"
    temp = path.with_suffix(".partial")
    temp.write_text(data, encoding="utf-8", newline="\n")
    temp.replace(path)


def worker(args) -> int:
    from .observe import Unavailable

    task, engine, host = args.worker
    target = args.work / f"{task}-{engine}.json"
    try:
        from .trial import run

        values = run(task, engine, args.work, host, 1 if args.quick else 5, args.quick)
    except (ImportError, Unavailable) as exc:
        reason = (
            str(exc) if isinstance(exc, Unavailable) else f"Missing {getattr(exc, 'name', engine)}"
        )
        save(target, {"status": "unavailable", "reason": reason, "engine": engine, "task": task})
        return 0
    save(target, values | {"status": "measured"})
    return 0


def capabilities() -> dict:
    from .observe import Unavailable, cuda_device, hardware

    result = hardware()
    try:
        result["cuda"] = cuda_device()
    except Unavailable as exc:
        result["cuda"] = None
        result["reason"] = str(exc)
    return result


def compare_all(args) -> dict:
    from .compare import compare
    from .kernels import ENGINES, GPU
    from .observe import hardware
    from .trial import spec_digest

    spec = spec_digest()
    details = hardware()
    config = json.loads(json.dumps(details))
    if config["nvml"]:
        config["nvml"].pop("free_bytes")
    host = hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()
    tasks = args.task or list(ENGINES)
    report = {
        "started": datetime.now(UTC).isoformat(),
        "hardware": details,
        "spec": spec,
        "host": host,
        "tasks": tasks,
        "device_request": args.device,
        "quick": args.quick,
        "reference": "pipelines/gpu/PROTOCOL.md",
        "engines": [],
        "comparisons": [],
    }
    folder = args.work
    folder.mkdir(parents=True, exist_ok=True)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    trials = {}
    for task in tasks:
        for engine in ENGINES[task]:
            if args.device == "cpu" and engine in GPU:
                continue
            key = f"{task}-{engine}"
            record = folder / f"{key}.json"
            prior = json.loads(record.read_text()) if args.resume and record.exists() else {}
            if (
                prior.get("status") == "measured"
                and prior.get("spec") == spec
                and prior.get("host") == host
                and prior.get("quick") == args.quick
                and "wall_seconds" in prior
                and all((folder / r["output"]).is_file() for r in prior["rows"])
            ):
                receipt = prior
            elif engine in GPU and not details["packages"]["cupy-cuda13x"]:
                receipt = {
                    "task": task,
                    "engine": engine,
                    "status": "unavailable",
                    "reason": "Install the Linux CUDA lock",
                }
            else:
                command = [
                    sys.executable,
                    "-m",
                    "pipelines.gpu.benchmark",
                    "--worker",
                    task,
                    engine,
                    host,
                    "--work",
                    str(folder),
                ]
                if args.quick:
                    command.append("--quick")
                print(f"Running {task} with {engine}", flush=True)
                begin = perf_counter()
                code: int | str
                with (folder / f"{key}.log").open("w", encoding="utf8") as log:
                    try:
                        completed = subprocess.run(command, timeout=args.timeout, stderr=log)
                        code = completed.returncode
                    except subprocess.TimeoutExpired:
                        code = "timeout"
                if code:
                    receipt = {"task": task, "engine": engine, "status": "failed", "exit": code}
                    print(f"{task} / {engine} failed. Inspect {key}.log", file=sys.stderr)
                else:
                    receipt = json.loads(record.read_text())
                receipt["wall_seconds"] = round(perf_counter() - begin, 4)
                receipt["quick"] = args.quick
                save(record, receipt)
            report["engines"].append(receipt)
            if receipt["status"] == "measured":
                if receipt["spec"] != spec:
                    raise RuntimeError("Experiment code changed. Start a fresh run.")
                for row in receipt["rows"]:
                    trials[task, engine, row["size"]] = row
            save(folder / "progress.json", report)
        for (case, engine, n), other in list(trials.items()):
            if case != task or engine == ENGINES[task][0]:
                continue
            defaults = [ENGINES[task][0]]
            if engine in GPU and len(ENGINES[task]) == 3:
                defaults.append(ENGINES[task][1])
            for ref in defaults:
                if (task, ref, n) in trials:
                    report["comparisons"].append(compare(task, trials[task, ref, n], other, folder))
    failures = [r for r in report["engines"] if r["status"] != "measured"]
    report["missing"] = [f"{r['task']}/{r['engine']}" for r in failures]
    report["failed_checks"] = sum(not row["eligible"] for row in report["comparisons"])
    report["finished"] = datetime.now(UTC).isoformat()
    report["complete"] = (
        not args.quick
        and not failures
        and not report["failed_checks"]
        and all(row["stable"] for row in trials.values())
    )
    save(args.report, report)
    return report


def main() -> int:
    configure()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--device",
        choices=["cpu", "auto", "cuda"],
        default="auto",
        help="Always run CPU baselines. auto permits missing CUDA, cuda requires all pairs.",
    )
    parser.add_argument(
        "--task", action="append", choices=["group", "trailing", "nearest", "ridge", "boost", "mlp"]
    )
    parser.add_argument("--work", type=Path, default=Path("runs/acceleration"))
    parser.add_argument("--report", type=Path, default=Path("runs/acceleration/results.json"))
    parser.add_argument("--probe", action="store_true")
    parser.add_argument(
        "--quick", action="store_true", help="Smoke test only. Never publish as a full run."
    )
    parser.add_argument(
        "--timeout", type=int, default=1200, help="Time limit in seconds per isolated process"
    )
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--worker", nargs=3, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        return worker(args)
    if args.probe:
        result = capabilities()
        print(json.dumps(result, indent=2))
        return int(args.device == "cuda" and not result["cuda"])
    if args.timeout < 5 or (args.task and len(set(args.task)) != len(args.task)):
        parser.error("Choose distinct tasks and allow at least five seconds")
    report = compare_all(args)
    print(
        json.dumps(
            {
                "report": str(args.report),
                "missing": report["missing"],
                "failed_checks": report["failed_checks"],
            }
        )
    )
    from .kernels import GPU

    for r in report["engines"]:
        if r["status"] == "failed" or (
            r["status"] != "measured" and (args.device == "cuda" or r["engine"] not in GPU)
        ):
            return 1
        if any(not row["stable"] for row in r.get("rows", [])):
            return 1
    return int(report["failed_checks"] > 0)


if __name__ == "__main__":
    raise SystemExit(main())
