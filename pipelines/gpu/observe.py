"""Process and device observations. NVML is optional and reports whole-card memory."""

import importlib.metadata as metadata
import os
import platform
import sys
import threading
from dataclasses import asdict, dataclass
from time import perf_counter_ns
from typing import Any

import psutil

MIB = 1024**2


def now() -> int:
    return perf_counter_ns()


def elapsed(start: int) -> float:
    return round((now() - start) / 1e6, 6)


def versions() -> dict:
    packages = (
        "numpy",
        "pandas",
        "pyarrow",
        "scikit-learn",
        "polars",
        "xgboost",
        "torch",
        "cupy-cuda13x",
        "cudf-cu13",
        "cuml-cu13",
        "nvidia-ml-py",
        "cuda-toolkit",
    )
    values: dict[str, str | None] = {}
    for name in packages:
        try:
            values[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            values[name] = None
    return values


@dataclass
class Card:
    name: str
    compute_capability: str | None
    driver: str
    total_bytes: int
    free_bytes: int


class Telemetry:
    def __init__(self):
        self.nv: Any = None
        self.card: Card | None = None
        self.reason: str | None = None
        try:
            import pynvml as nv

            nv.nvmlInit()
            self.handle = nv.nvmlDeviceGetHandleByIndex(0)
            memory = nv.nvmlDeviceGetMemoryInfo(self.handle)
            try:
                capability = ".".join(map(str, nv.nvmlDeviceGetCudaComputeCapability(self.handle)))
            except nv.NVMLError:
                capability = None
            self.card = Card(
                str(nv.nvmlDeviceGetName(self.handle)),
                capability,
                str(nv.nvmlSystemGetDriverVersion()),
                int(memory.total),
                int(memory.free),
            )
            self.nv = nv
        except (ImportError, OSError, RuntimeError) as exc:
            self.reason = type(exc).__name__
        except Exception as exc:
            # WSL can expose CUDA but omit individual management APIs.
            if type(exc).__module__ != "pynvml":
                raise
            self.reason = type(exc).__name__

    def used(self) -> int | None:
        if self.nv is None:
            return None
        try:
            return int(self.nv.nvmlDeviceGetMemoryInfo(self.handle).used)
        except self.nv.NVMLError:
            return None

    def close(self) -> None:
        if self.nv is not None:
            self.nv.nvmlShutdown()
            self.nv = None


def hardware() -> dict:
    cpu = platform.processor()
    if sys.platform.startswith("linux"):
        with open("/proc/cpuinfo", encoding="utf-8") as f:
            cpu = next(
                (line.split(":", 1)[-1].strip() for line in f if line.startswith("model name")), cpu
            )
    stats = Telemetry()
    try:
        return {
            "cpu": cpu,
            "logical": psutil.cpu_count(),
            "ram_bytes": psutil.virtual_memory().total,
            "os": platform.platform(),
            "python": platform.python_version(),
            "thread_cap": int(os.environ.get("OMP_NUM_THREADS", "2")),
            "packages": versions(),
            "nvml": asdict(stats.card) if stats.card else None,
            "nvml_error": stats.reason,
        }
    finally:
        stats.close()


class Monitor:
    def __init__(self, telemetry: Telemetry):
        self.device = telemetry
        self.process = psutil.Process()
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.samples = 0
        self.peak = 0
        self.gpu_peak: int | None = None

    def _sample(self) -> None:
        self.peak = max(self.peak, self.process.memory_info().rss)
        used = self.device.used()
        if used is not None:
            self.gpu_peak = max(self.gpu_peak or 0, used)
        self.samples += 1

    def _loop(self) -> None:
        while not self.stop.wait(0.02):
            self._sample()

    def __enter__(self) -> "Monitor":
        self._sample()
        self.original = self.peak
        self.gpu_before = self.gpu_peak
        self.thread.start()
        return self

    def __exit__(self, *_) -> None:
        self.stop.set()
        self.thread.join()
        self._sample()

    def result(self) -> dict:
        return {
            "rss_start": self.original,
            "rss_peak": self.peak,
            "observations": self.samples,
            "board_start": self.gpu_before,
            "board_peak": self.gpu_peak,
        }


class Unavailable(RuntimeError):
    """The requested accelerated path cannot be measured on this host."""


def cuda_device() -> dict:
    """Confirm actual CUDA operations before reporting availability."""
    try:
        import cupy as cp

        if cp.cuda.runtime.getDeviceCount() < 1:
            raise Unavailable("No visible CUDA device")
        info = cp.cuda.runtime.getDeviceProperties(0)
        free, total = cp.cuda.runtime.memGetInfo()
        # Reserve at least 512 MiB for the desktop and other active processes.
        if free < 768 * MIB:
            raise Unavailable("Too little free device memory for a safe trial")
        trial = cp.asarray([1, 3, 5], dtype=cp.int32)
        if int(cp.sum(trial).get()) != 9:
            raise Unavailable("CUDA arithmetic check failed")
        cp.cuda.runtime.deviceSynchronize()
        return {
            "device": info["name"].decode() if isinstance(info["name"], bytes) else info["name"],
            "capability": f"{info['major']}.{info['minor']}",
            "runtime": int(cp.cuda.runtime.runtimeGetVersion()),
            "driver": int(cp.cuda.runtime.driverGetVersion()),
            "free": int(free),
            "total": int(total),
        }
    except Unavailable:
        raise
    except Exception as exc:
        raise Unavailable(f"CUDA probe failed ({type(exc).__name__})") from exc
