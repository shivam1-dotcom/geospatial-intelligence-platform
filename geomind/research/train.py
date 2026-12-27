"""Train optional neural challengers. Never change the selected reference booster."""

import gc
import platform
import time
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import psutil
import torch
import torch_geometric
from safetensors.torch import load_file, save_file
from torch import Tensor

from geomind.config import HORIZONS, Settings
from geomind.forecasting.metrics import EDGES, Intervals, losses
from geomind.forecasting.train import revision
from geomind.ingestion import weather
from geomind.ingestion.registry import resolve
from geomind.io import checksum, fingerprint, read_json, staged, write_json
from geomind.lake.panel import Panel
from geomind.research.graph import read
from geomind.research.neural import ARCHITECTURES, Forecaster
from geomind.research.windows import Batch, Split, Windows


@dataclass(frozen=True)
class Options:
    model: str = "stgcn"
    width: int = 16
    dropout: float = 0.1
    connected: bool = True
    weather: bool = False
    seed: int = 42
    epochs: int = 6
    max_times: int = 1536
    batch: int = 16
    lr: float = 0.004
    device: str = "cpu"

    def __post_init__(self) -> None:
        if self.model not in ARCHITECTURES or self.width % 2 or not 4 <= self.width <= 128:
            raise ValueError("Check neural architecture or width")
        if not (
            0 <= self.dropout < 1
            and 0 < self.lr <= 0.2
            and 1 <= self.batch <= 128
            and self.epochs >= 1
            and self.max_times >= 1
        ):
            raise ValueError("Check training parameters")
        if self.device not in ("cpu", "cuda") or (
            self.device == "cuda" and not torch.cuda.is_available()
        ):
            raise ValueError("Choose CPU or an available CUDA runtime")


def tensors(x: Batch, device: str) -> tuple[Tensor, ...]:
    return tuple(torch.from_numpy(a).to(device) for a in (x.history, x.context, x.prior, x.band))


@torch.no_grad()
def predict(net: Forecaster, w: Windows, issues: np.ndarray, opt: Options) -> np.ndarray:
    net.eval()
    output = np.empty((len(issues), w.node_count, 3), dtype="f")
    for i in range(0, len(issues), opt.batch):
        subset = issues[i : i + opt.batch]
        output[i : i + len(subset)] = net(*tensors(w.inputs(subset), opt.device)).cpu().numpy()
    if not np.isfinite(output).all() or (output < 0).any():
        raise ValueError("Invalid forecasts")
    return output


def model(cfg: Settings, opt: Options) -> tuple[Forecaster, Windows, dict]:
    torch.set_num_threads(cfg.threads)
    torch.manual_seed(opt.seed)
    torch.use_deterministic_algorithms(True)
    graph, info = read(cfg)
    panel = Panel.read(cfg)
    meteorology = weather.features(cfg, panel.times) if opt.weather else None
    w = Windows(panel, meteorology)
    net = Forecaster(opt.model, graph, w.width, opt.width, opt.dropout, opt.connected).to(
        opt.device
    )
    root = Path(__file__).parent
    config = {
        "options": asdict(opt),
        "dataset": panel.dataset,
        "graph": info["id"],
        "weather_sha": checksum(resolve(cfg.home, weather.SOURCE)) if opt.weather else None,
        "weather_lag_hours": weather.DELAY if opt.weather else None,
        "node_ids": graph.ids.tolist(),
        "context_dim": w.width,
        "threads": cfg.threads,
        "torch": str(torch.__version__),
        "pyg": torch_geometric.__version__,
        "numpy": np.__version__,
        "implementation": fingerprint(
            [checksum(root / name) for name in ("graph.py", "neural.py", "windows.py", "train.py")]
            + [checksum(Path(weather.__file__))]
        ),
    }
    return net, w, config


def fit(net: Forecaster, w: Windows, opt: Options, home: Path) -> dict:
    times = w.times("train")
    rng = np.random.default_rng(opt.seed)
    times = np.sort(rng.choice(times, min(len(times), opt.max_times), replace=False))
    # Equally spaced issue subset used for epoch selection. No calibration/test access here.
    tune = w.times("validation")[::4]
    reference = w.labels(tune)
    optimizer = torch.optim.AdamW(net.parameters(), lr=opt.lr, weight_decay=0.001)
    scale = torch.tensor([1.0, 2.0, 4.0], device=opt.device)
    best = float("inf")
    chosen = 0
    history = []
    for epoch in range(1, opt.epochs + 1):
        start = time.perf_counter()
        net.train()
        order = rng.permutation(times)
        total = 0.0
        for k in range(0, len(order), opt.batch):
            t = order[k : k + opt.batch]
            p = net(*tensors(w.inputs(t), opt.device))
            y = torch.from_numpy(w.labels(t)).to(opt.device)
            # Count objective with a small absolute-error term, normalized by horizon.
            loss = ((p - y * p.log() + 0.15 * (y - p).abs()) / scale).mean()
            if not torch.isfinite(loss):
                raise ValueError("Non-finite training objective")
            optimizer.zero_grad(set_to_none=True)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(net.parameters(), 2.0, error_if_nonfinite=True)
            optimizer.step()
            total += len(t) * loss.item()
        error = np.abs(reference - predict(net, w, tune, opt)).mean(axis=(0, 1), dtype="float64")
        score = float(np.mean(error / [1, 2, 4]))
        if score < best:
            best, chosen = score, epoch
            with staged(home / "weights.safetensors") as tmp:
                save_file(net.state_dict(), str(tmp))
        record = {
            "epoch": epoch,
            "train_objective": total / len(times),
            "validation_mae": error.tolist(),
            "selection_score": score,
            "seconds": round(time.perf_counter() - start, 3),
        }
        history.append(record)
        write_json(home / "learning.json", history)
        print(
            f"{opt.model} epoch {epoch}/{opt.epochs} development MAE {error.round(4).tolist()} in {record['seconds']}s",
            flush=True,
        )
    net.load_state_dict(load_file(str(home / "weights.safetensors"), device=opt.device))
    net.eval()
    return {
        "epochs": history,
        "selected_epoch": chosen,
        "selection_issues": len(tune),
        "training_issues": len(times),
        "time_hash": fingerprint(times.tolist()),
        "criterion": "Minimum development MAE averaged after dividing by horizon in quarter-hours, every fourth validation issue",
    }


def score(net: Forecaster, w: Windows, opt: Options, home: Path) -> dict:
    summary: dict = {str(h): {} for h in HORIZONS}
    training = w.times("train")
    total = np.zeros(3)
    for start in range(0, len(training), 256):
        issues = training[start : start + 256]
        seasonal = np.abs(w.labels(issues) - w.labels(w.week[issues]))
        total += seasonal.sum(axis=(0, 1), dtype="float64")
    scale = total / (len(training) * w.node_count)
    interval: dict[int, Intervals] = {}
    splits: tuple[Split, ...] = ("validation", "calibration", "test")
    for split in splits:
        t = w.times(split)
        actual = w.labels(t)
        prediction = predict(net, w, t, opt)
        for j, h in enumerate(HORIZONS):
            y, p = actual[..., j].ravel(), prediction[..., j].ravel()
            if split == "calibration":
                interval[h] = Intervals.fit(y, p)
                summary[str(h)]["calibration"] = asdict(interval[h])
            else:
                summary[str(h)]["training_scale"] = float(scale[j])
                summary[str(h)][split] = losses(y, p, float(scale[j]), intervals=interval.get(h))
        if split == "test":
            with staged(home / "predictions.npz") as tmp:
                np.savez_compressed(tmp, t=t, prediction=prediction)
        del actual, prediction
        gc.collect()
    return summary


def train(cfg: Settings, opt: Options, force: bool = False) -> dict:
    start = time.perf_counter()
    code = revision()
    net, w, config = model(cfg, opt)
    run = fingerprint(config)
    home = cfg.home / "research" / cfg.profile / run
    manifest = home / "run.json"
    if manifest.is_file() and not force:
        previous = read_json(manifest)
        if previous.get("id") == run and all(
            (home / name).is_file() and checksum(home / name) == sha
            for name, sha in previous["files"].items()
        ):
            return previous
    print(f"Training {run} on {opt.device} with {w.node_count} zones", flush=True)
    learning = fit(net, w, opt, home)
    metrics = score(net, w, opt, home)
    result = {
        "id": run,
        "config": config,
        "data_period": w.p.study.model_dump(mode="json"),
        "revision": code,
        "created": datetime.now(UTC).isoformat(),
        "duration_s": round(time.perf_counter() - start, 3),
        "parameters": sum(p.numel() for p in net.parameters()),
        "edge_mix": net.mix.detach().softmax(0).cpu().tolist()
        if opt.model == "stgcn" and opt.connected
        else None,
        "host": {
            "cores": psutil.cpu_count(),
            "ram_bytes": psutil.virtual_memory().total,
            "system": platform.system(),
            "python": platform.python_version(),
            "cpu": platform.processor(),
        },
        "interval_edges": list(EDGES),
        "learning": learning,
        "horizons": metrics,
        "files": {
            name: checksum(home / name)
            for name in ("predictions.npz", "weights.safetensors", "learning.json")
        },
    }
    write_json(manifest, result)
    return result


def restore(cfg: Settings, home: Path) -> tuple[Forecaster, Windows, Options]:
    meta = read_json(home / "run.json")
    opt = Options(**meta["config"]["options"])
    net, w, config = model(cfg, opt)
    path = home / "weights.safetensors"
    if fingerprint(config) != meta["id"] or checksum(path) != meta["files"][path.name]:
        raise ValueError("Model, environment or graph differs from the selected run")
    net.load_state_dict(load_file(str(path), device=opt.device))
    return net.eval(), w, opt
