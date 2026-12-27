"""Read one release, then time complete independent calls in a single-engine worker."""

import gc
import hashlib
import json
from pathlib import Path
from statistics import median

import numpy as np
from threadpoolctl import threadpool_limits

from .compare import MODELS, quality, summary
from .kernels import Kernel
from .observe import Monitor, Telemetry, Unavailable, elapsed, now
from .sources import SIZES, Inputs, array_hash, file_hash, prepare


def spec_digest() -> str:
    home = Path(__file__).parent
    members = sorted([*home.glob("*.py"), home / "requirements.txt", home / "PROTOCOL.md"])
    return hashlib.sha256(
        json.dumps([(f.name, file_hash(f)) for f in members]).encode()
    ).hexdigest()


def tune(kernel: Kernel, data: Inputs) -> dict:
    if kernel.task != "nearest":
        raise ValueError("Chunk tuning requires coordinates")
    results: dict[str, dict] = {}
    reference = None
    for size in (1024, 4096, 8192):
        kernel.chunk = size
        obs = kernel.execute(data)
        if reference is None:
            reference = obs.output
        if not quality("nearest", reference, obs.output)["passed"]:
            raise ValueError("Chunk size changed the closest site")
        values = [kernel.execute(data).timings["total"] for _ in range(5)]
        results[str(size)] = {"samples_ms": values, "median_ms": median(values)}
    kernel.chunk = int(min(results, key=lambda s: results[s]["median_ms"]))
    return {"size": data.size, "selected": kernel.chunk, "candidates": results}


def measure(kernel: Kernel, source: Inputs, folder: Path, device: Telemetry, repeats: int) -> dict:
    task, engine, n = kernel.task, kernel.engine, source.size
    args_hash = source.digest()
    y = source.arrays[3] if task in MODELS else np.empty(0)
    first = kernel.execute(source)
    samples = []
    consistency = []
    peaks = []
    with Monitor(device) as stats:
        for _ in range(repeats):
            value = kernel.execute(source)
            samples.append(value.timings)
            if value.tensor_peak is not None:
                peaks.append(value.tensor_peak)
            consistency.append(quality(task, first.output, value.output, y))
            del value
    if args_hash != source.digest():
        raise ValueError("Kernel mutated the input")
    output = f"{task}-{engine}-{n}.npz"
    np.savez(folder / output, values=first.output, labels=y)
    return dict(
        task=task,
        size=n,
        engine=engine,
        release=source.release,
        device=kernel.device,
        input=args_hash,
        repeats=repeats,
        output=output,
        digest=array_hash(first.output),
        first_call_ms=first.timings,
        measurements_ms=samples,
        times_ms=summary(samples),
        stable=all(r["passed"] for r in consistency),
        repeat_checks=consistency,
        memory_bytes=stats.result() | {"tensor_peak": max(peaks, default=None)},
        score_mae=float(np.mean(np.abs(first.output - y))) if len(y) else None,
        shape=list(first.output.shape),
        chunk=kernel.chunk if task == "nearest" and engine != "balltree" else None,
    )


def run(
    task: str, engine: str, folder: Path, host: str, repeats: int = 5, quick: bool = False
) -> dict:
    spec = spec_digest()
    start = now()
    kernel = Kernel(task, engine)
    info: dict = dict(
        task=task,
        engine=engine,
        device=kernel.device,
        cuda=kernel.cuda,
        setup_ms=elapsed(start),
        spec=spec,
        host=host,
        rows=[],
        tuning=None,
    )
    monitor = Telemetry()
    folder.mkdir(parents=True, exist_ok=True)
    try:
        with threadpool_limits(limits=2):
            if task == "nearest" and kernel.gpu:
                info["tuning"] = tune(kernel, prepare(task, SIZES[task][1]))
            for n in SIZES[task][0:1] if quick else SIZES[task]:
                begin = now()
                data = prepare(task, n)
                setup = elapsed(begin)
                if kernel.gpu:
                    from .observe import MIB

                    if kernel.xp.cuda.runtime.memGetInfo()[0] < 512 * MIB:
                        raise Unavailable("Device headroom exhausted")
                row = measure(kernel, data, folder, monitor, repeats)
                info["rows"].append(row | dict(host=host, spec=spec, prepare_ms=setup))
                del data
                gc.collect()
                print(
                    json.dumps(
                        {
                            "task": task,
                            "engine": engine,
                            "size": n,
                            "stable": row["stable"],
                            "median_ms": row["times_ms"]["total"]["median"],
                        }
                    ),
                    flush=True,
                )
    finally:
        monitor.close()
    if spec != spec_digest():
        raise RuntimeError("Experiment software changed while measuring")
    return info
