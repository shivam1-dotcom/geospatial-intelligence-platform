"""Novelty and reconstruction detectors for time-of-week residuals."""

from pathlib import Path
from time import perf_counter

import numpy as np
import torch
from safetensors.torch import load_file, save_file
from sklearn.ensemble import IsolationForest
from sklearn.neighbors import LocalOutlierFactor
from sklearn.svm import OneClassSVM
from torch import Tensor, nn

from geomind.anomalies.ranks import METHODS
from geomind.anomalies.signals import LENGTH, Batch, Signals
from geomind.io import checksum, fingerprint, staged, verify_bundle, write_json

PARAMETERS = {
    "seed": 42,
    "sample": 49152,
    "trees": 96,
    "forest_sample": 256,
    "lof_sample": 4096,
    "neighbours": 20,
    "svm_sample": 4096,
    "nu": 0.03,
    "gamma": 0.2,
    "epochs": 8,
    "lr": 0.003,
    "batch_size": 256,
    "hidden": 12,
    "bottleneck": 4,
}
FILES = ("features.npz", "dense.safetensors", "lstm.safetensors")


class Dense(nn.Module):
    def __init__(self, width: int = 12, latent: int = 4):
        super().__init__()
        self.model = nn.Sequential(
            nn.Linear(LENGTH * 2, width),
            nn.SiLU(),
            nn.Linear(width, latent),
            nn.SiLU(),
            nn.Linear(latent, width),
            nn.SiLU(),
            nn.Linear(width, LENGTH * 2),
        )

    def forward(self, x: Tensor) -> Tensor:
        return self.model(x.flatten(1)).view_as(x)


class Recurrent(nn.Module):
    """Decode only the fixed-size final state, with no teacher forcing or skip path."""

    def __init__(self, width: int = 12, latent: int = 4):
        super().__init__()
        self.encode = nn.LSTM(2, width, batch_first=True)
        self.compress = nn.Sequential(nn.Linear(width, latent), nn.Tanh())
        self.decode = nn.LSTM(latent, width, batch_first=True)
        self.out = nn.Linear(width, 2)

    def forward(self, x: Tensor) -> Tensor:
        _, (state, _) = self.encode(x)
        z = self.compress(state[-1])
        y, _ = self.decode(z[:, None, :].expand(-1, x.shape[1], -1))
        return self.out(y)


def learn(net: nn.Module, samples: np.ndarray, params: dict) -> dict:
    start = perf_counter()
    data = torch.from_numpy(samples)
    generator = torch.Generator().manual_seed(params["seed"])
    opt = torch.optim.Adam(net.parameters(), lr=params["lr"])
    loss_fn = nn.SmoothL1Loss()
    net.train()
    trace = []
    for _ in range(params["epochs"]):
        loss = 0.0
        for part in torch.randperm(len(data), generator=generator).split(params["batch_size"]):
            x = data[part]
            opt.zero_grad(set_to_none=True)
            err = loss_fn(net(x), x)
            if not torch.isfinite(err):
                raise ValueError("Invalid reconstruction error")
            err.backward()
            nn.utils.clip_grad_norm_(net.parameters(), 2.0)
            opt.step()
            loss += float(err.detach()) * len(x)
        trace.append(loss / len(data))
    net.eval()
    return {
        "train_loss": trace,
        "parameters": sum(a.numel() for a in net.parameters()),
        "seconds": perf_counter() - start,
    }


@torch.inference_mode()
def error(net: nn.Module, x: Tensor) -> np.ndarray:
    loss = (net(x) - x).square().mean(dim=2)
    return (0.5 * loss[:, -1] + 0.5 * loss.mean(1)).cpu().numpy()


class Detectors:
    def __init__(self, x: np.ndarray, params: dict):
        if (
            x.ndim != 2
            or x.shape[1] != 5
            or len(x) < params["neighbours"] + 1
            or not np.isfinite(x).all()
        ):
            raise ValueError("Invalid novelty reference")
        self.params = params
        self.forest = IsolationForest(
            n_estimators=params["trees"],
            max_samples=min(params["forest_sample"], len(x)),
            random_state=params["seed"],
            n_jobs=1,
        ).fit(x)
        self.lof = LocalOutlierFactor(
            n_neighbors=params["neighbours"], algorithm="kd_tree", novelty=True, n_jobs=1
        ).fit(x[: params["lof_sample"]])
        self.svm = OneClassSVM(
            nu=params["nu"], gamma=params["gamma"], kernel="rbf", cache_size=32
        ).fit(x[: params["svm_sample"]])
        torch.manual_seed(params["seed"])
        self.dense = Dense(params["hidden"], params["bottleneck"])
        self.lstm = Recurrent(params["hidden"], params["bottleneck"])

    @classmethod
    def restore(cls, root: Path) -> "Detectors":
        """Refit deterministic novelty estimators on the saved bounded training matrix."""
        meta = verify_bundle(root, FILES)
        with np.load(root / FILES[0], allow_pickle=False) as sample:
            obj = cls(sample["x"], meta["params"])
        for name in ("dense", "lstm"):
            model = getattr(obj, name)
            model.load_state_dict(load_file(str(root / f"{name}.safetensors")), strict=True)
            model.eval()
        return obj

    def score(self, batch: Batch) -> np.ndarray:
        x = batch.features
        seq = torch.from_numpy(batch.sequence)
        scores = {
            "z": np.abs(batch.z),
            "mad": np.abs(batch.robust),
            "isolation": -self.forest.score_samples(x),
            "lof": -self.lof.score_samples(x),
            "svm": -self.svm.decision_function(x),
            "dense": error(self.dense, seq),
            "lstm": error(self.lstm, seq),
            "cusum": batch.change,
            "spatial": np.abs(batch.spatial),
        }
        values = np.stack([scores[k] for k in METHODS], axis=1).astype("f")
        if not np.isfinite(values).all():
            raise ValueError("Invalid anomaly score")
        return values


def train(
    bank: Signals, start: int, stop: int, dest: Path, info: dict, params: dict | None = None
) -> tuple[Detectors, dict]:
    if not LENGTH <= start < stop <= len(bank.y):
        raise ValueError("Need historical training boundaries")
    cfg = {**PARAMETERS, **(params or {})}
    rng = np.random.default_rng(cfg["seed"])
    n = bank.y.shape[1]
    total = (stop - start) * n
    rows = rng.choice(total, min(total, cfg["sample"]), replace=False)
    t, j = np.divmod(rows, n)
    data = bank.batch(t + start, j)
    begin = perf_counter()
    model = Detectors(data.features, cfg)
    timings: dict = {"novelty_fit": perf_counter() - begin}
    with staged(dest / FILES[0]) as temp:
        np.savez_compressed(temp, x=data.features, t=t + start, j=j, allow_pickle=False)
    for name in ("dense", "lstm"):
        net = getattr(model, name)
        timings[name] = learn(net, data.sequence, cfg)
        with staged(dest / f"{name}.safetensors") as tmp:
            save_file(net.state_dict(), str(tmp))
    spec = {
        "schema": 1,
        "params": cfg,
        "source": info,
        "first": start,
        "stop": stop,
        "training_examples": len(t),
        "methods": list(METHODS),
        "files": {f: checksum(dest / f) for f in FILES},
    }
    write_json(dest / "manifest.json", {**spec, "id": fingerprint(spec)})
    opaque = Detectors.restore(dest)
    holdout = np.arange(min(len(bank.y) - stop, 128)) + stop
    if not len(holdout):
        raise ValueError("Need an independent model reload probe")
    probe = bank.batch(holdout, holdout % n)
    original = model.score(probe)
    replay = opaque.score(probe)
    if not np.array_equal(original, replay):
        raise ValueError("Anomaly model restoration did not match")
    return opaque, {
        "timings": timings,
        "training_examples": len(t),
        "restored_rows": len(holdout),
        "model_id": fingerprint(spec),
        "support_vectors": int(model.svm.n_support_.sum()),
    }


def run(bank: Signals, detector: Detectors, first: int, stop: int, block: int = 8192) -> np.ndarray:
    if not LENGTH <= first < stop <= len(bank.y) or not 1 <= block <= 65536:
        raise ValueError("Invalid score window")
    n = bank.y.shape[1]
    total = (stop - first) * n
    out = np.empty((total, len(METHODS)), dtype="f")
    start = perf_counter()
    last = start
    for begin in range(0, total, block):
        idx = np.arange(begin, min(total, begin + block))
        t, j = np.divmod(idx, n)
        out[begin : begin + len(idx)] = detector.score(bank.batch(t + first, j))
        if perf_counter() - last > 15:
            print(
                "Scored",
                int(idx[-1] + 1),
                "of",
                total,
                "in",
                round(perf_counter() - start, 1),
                "s",
                flush=True,
            )
            last = perf_counter()
    return out.reshape((stop - first, n, len(METHODS)))
