"""Identical data contracts for accelerated and CPU analytical workflows."""

import json
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

from .observe import Unavailable, cuda_device, elapsed, now
from .sources import SEED, Inputs

ENGINES = {
    "group": ("pandas", "polars", "cudf"),
    "trailing": ("numpy", "cupy"),
    "nearest": ("numpy", "balltree", "cupy"),
    "ridge": ("sklearn", "cuml"),
    "boost": ("xgb-cpu", "xgb-cuda"),
    "mlp": ("torch-cpu", "torch-cuda"),
}
GPU = {"cudf", "cupy", "cuml", "xgb-cuda", "torch-cuda"}
RADIUS = 6371008.8


def trailing(xp: Any, pickups: Any) -> Any:
    # Take the sum over [i-3,i]. Leave the first three incomplete frames out.
    sums = xp.cumsum(pickups, axis=0, dtype=xp.int64)
    result = sums[3:].copy()
    result[1:] -= sums[:-4]
    return result


def nearest(xp: Any, nodes: Any, sites: Any, chunk: int) -> Any:
    """Exhaustive spherical distances, with bounded matrix height."""
    if chunk < 1:
        raise ValueError("A positive chunk size is required")
    output = xp.empty((len(nodes), 2), dtype=xp.float64)
    lat, lon = sites[:, 0], sites[:, 1]
    for pos in range(0, len(nodes), chunk):
        a = nodes[pos : pos + chunk]
        p, q = a[:, 0:1], a[:, 1:2]
        h = xp.sin((p - lat) * 0.5) ** 2 + xp.cos(p) * xp.cos(lat) * xp.sin((q - lon) * 0.5) ** 2
        best = xp.argmin(h, axis=1)
        term = xp.clip(h[xp.arange(len(a)), best], 0.0, 1.0)
        output[pos : pos + len(a), 0] = best
        output[pos : pos + len(a), 1] = 2 * RADIUS * xp.arcsin(xp.sqrt(term))
    return output


@dataclass
class Observation:
    output: np.ndarray
    timings: dict[str, float]
    tensor_peak: int | None = None


class Kernel:
    def __init__(self, task: str, engine: str):
        if engine not in ENGINES[task]:
            raise ValueError("Unsupported task/engine pair")
        self.task = task
        self.engine = engine
        self.gpu = engine in GPU
        self.xp: Any = np
        self.device = "cuda" if self.gpu else "cpu"
        self.cuda = None
        self.chunk = 4096
        if self.gpu:
            self.cuda = cuda_device()
            import cupy as cp

            self.xp = cp
        self._import()

    def _import(self) -> None:
        if self.engine == "polars":
            import polars as pl

            self.pl = pl
        if self.engine == "cudf":
            import cudf

            self.cudf = cudf
        if self.engine == "balltree":
            from sklearn.neighbors import BallTree

            self.tree = BallTree
        if self.engine == "sklearn":
            from sklearn.linear_model import Ridge

            self.ridge: Any = Ridge
        if self.engine == "cuml":
            from cuml.linear_model import Ridge as CudaRidge

            self.ridge = CudaRidge
        if self.task == "boost":
            import xgboost as xgb

            self.xgb = xgb
        if self.task == "mlp":
            import torch

            self.torch = torch
            torch.set_num_threads(2)
            if self.gpu:
                if not torch.cuda.is_available():
                    raise Unavailable("PyTorch cannot see a CUDA device")
                torch.backends.cuda.matmul.allow_tf32 = False
                torch.backends.cudnn.allow_tf32 = False

    def _sync(self) -> None:
        if self.gpu:
            self.xp.cuda.runtime.deviceSynchronize()

    def execute(self, data: Inputs) -> Observation:
        self._sync()
        if self.engine == "torch-cuda":
            self.torch.cuda.reset_peak_memory_stats()
        start = now()
        data_in = self._input(data)
        self._sync()
        a = now()
        result = self._compute(data_in)
        self._sync()
        b = now()
        host = self._output(result)
        self._sync()
        ms = elapsed(start)
        if not isinstance(host, np.ndarray):
            raise TypeError("The result must be on the host")
        peak = None
        if self.engine == "torch-cuda":
            peak = int(self.torch.cuda.max_memory_allocated())
        return Observation(
            host,
            {
                "total": ms,
                "input": (a - start) / 1e6,
                "compute": (b - a) / 1e6,
                "output": round(ms - (b - start) / 1e6, 6),
            },
            peak,
        )

    def _input(self, data: Inputs) -> Any:
        arrays = data.arrays
        if self.task == "group":
            cols = dict(zip(("key", "p", "a"), arrays, strict=True))
            if self.engine == "cudf":
                return self.cudf.DataFrame(cols)
            if self.engine == "polars":
                return self.pl.DataFrame(cols)
            return pd.DataFrame(cols, copy=False)
        if self.task == "mlp":
            return tuple(
                self.torch.as_tensor(a, dtype=self.torch.float32, device=self.device)
                for a in arrays[:3]
            )
        if self.task == "boost":
            return tuple(self.xp.asarray(a, dtype=self.xp.float32) for a in arrays[:3])
        return tuple(self.xp.asarray(a) for a in arrays[:3])

    def _output(self, result: Any) -> np.ndarray:
        if self.engine == "cudf":
            return result.to_pandas().to_numpy(dtype="int64")
        if self.task == "group":
            return result.to_numpy().astype("int64", copy=False)
        if self.task == "mlp":
            if result.device.type != self.device:
                raise Unavailable("Training returned on the wrong device")
            return result.detach().cpu().numpy()
        if self.gpu:
            if not isinstance(result, self.xp.ndarray):
                raise Unavailable("CUDA computation did not produce a device array")
            return self.xp.asnumpy(result)
        return result

    def _compute(self, values: Any) -> Any:
        xp = self.xp
        if self.task == "group":
            if self.engine == "polars":
                pl = self.pl
                return values.group_by("key").agg(pl.col("p").sum(), pl.col("a").sum()).sort("key")
            return (
                values.groupby("key", sort=False)[["p", "a"]]
                .sum()
                .reset_index()
                .sort_values("key")[["key", "p", "a"]]
            )
        if self.task == "trailing":
            return trailing(xp, *values)
        if self.task == "nearest":
            nodes, sites = values
            if self.engine == "balltree":
                distance, idx = self.tree(sites, metric="haversine").query(nodes, k=1)
                return np.column_stack((idx[:, 0], distance[:, 0] * RADIUS))
            return nearest(xp, nodes, sites, self.chunk)
        x, y, q = values
        if self.task == "ridge":
            args = {"output_type": "cupy", "solver": "eig"} if self.gpu else {"solver": "cholesky"}
            model = self.ridge(alpha=1.0, fit_intercept=True, **args)
            return xp.maximum(0.0, model.fit(x, y).predict(q).reshape(-1))
        if self.task == "boost":
            xgb = self.xgb
            params = {
                "device": self.device,
                "tree_method": "hist",
                "max_bin": 128,
                "learning_rate": 0.15,
                "max_depth": 6,
                "objective": "count:poisson",
                "nthread": 2,
                "seed": SEED,
            }
            source = xgb.QuantileDMatrix(x, label=y, nthread=2, max_bin=128)
            booster = xgb.train(params, source, num_boost_round=64)
            config = json.loads(booster.save_config())
            device = config["learner"]["generic_param"]["device"].split(":")[0]
            if device != self.device:
                raise Unavailable("XGBoost substituted another compute device")
            return booster.inplace_predict(q)
        return self._train(x, y, q)

    def _train(self, x: Any, y: Any, q: Any) -> Any:
        torch = self.torch
        nn = torch.nn
        torch.manual_seed(SEED)
        model = nn.Sequential(
            nn.Linear(x.shape[1], 64), nn.ReLU(), nn.Linear(64, 64), nn.ReLU(), nn.Linear(64, 1)
        )
        model.to(self.device)
        optim = torch.optim.Adam(model.parameters(), lr=0.008, foreach=False)
        targets = torch.log1p(y)
        rng = np.random.default_rng(SEED)
        for _ in range(3):
            order = torch.as_tensor(rng.permutation(len(x)), device=self.device)
            for part in order.split(2048):
                optim.zero_grad(set_to_none=True)
                loss = nn.functional.mse_loss(model(x[part]).flatten(), targets[part])
                loss.backward()
                optim.step()
        model.eval()
        with torch.no_grad():
            return torch.expm1(model(q).flatten()).clamp_min(0)
