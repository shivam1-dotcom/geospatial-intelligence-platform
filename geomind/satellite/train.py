"""Fit compact segmentation and paired change networks on spatially separated cores."""

import gc
from collections.abc import Iterator
from dataclasses import asdict
from pathlib import Path
from time import perf_counter

import numpy as np
import torch
from safetensors.torch import load_file, save_file
from torch import Tensor, nn
from torch.nn import functional as F

from geomind.io import checksum, staged, write_json
from geomind.satellite.grid import FEATURES
from geomind.satellite.infer import Predictor, assess, change_arrays, score_change, sliding
from geomind.satellite.metrics import threshold_on_validation
from geomind.satellite.split import (
    CORE,
    PATCH,
    SEED,
    Normalizer,
    Tile,
    archive,
    change_label,
    load_split,
    version,
)
from geomind.satellite.vision import create

BATCH = 8


def transform_pair(
    x: np.ndarray, y: np.ndarray, rotation: int, flip: bool
) -> tuple[np.ndarray, np.ndarray]:
    a = np.rot90(x, rotation, axes=(-2, -1))
    b = np.rot90(y, rotation, axes=(-2, -1))
    return (a[..., ::-1], b[..., ::-1]) if flip else (a, b)


def normalize(norm: Normalizer, x: np.ndarray, paired: bool) -> np.ndarray:
    if paired:
        n, c, h, w = x.shape
        if c != 2 * len(FEATURES):
            raise ValueError("Expected aligned paired channels")
        return norm.apply(x.reshape(n, 2, c // 2, h, w)).reshape(x.shape)
    return norm.apply(x)


def batches(
    data: list[Tile], norm: Normalizer, rng: np.random.Generator, paired: bool
) -> Iterator[tuple[Tensor, Tensor]]:
    samples = [
        (i, k, y, x)
        for i in range(len(data))
        for k in range(1 if paired else 2)
        for y in range(0, CORE, PATCH)
        for x in range(0, CORE, PATCH)
    ]
    rng.shuffle(samples)
    for start in range(0, len(samples), BATCH):
        pixels = []
        labels = []
        for index, k, y, x in samples[start : start + BATCH]:
            tile = data[index]
            value = tile.raw[..., y : y + PATCH, x : x + PATCH]
            target = tile.labels[..., y : y + PATCH, x : x + PATCH]
            if paired:
                one = value.reshape(-1, PATCH, PATCH)
                label = change_label(target)
            else:
                one, label = value[k], target[k]
            a, b = transform_pair(one, label, int(rng.integers(4)), bool(rng.integers(2)))
            pixels.append(a)
            labels.append(b)
        stacked = np.stack(labels)
        if stacked.any():
            yield (
                torch.from_numpy(normalize(norm, np.stack(pixels), paired)),
                torch.from_numpy(stacked.astype("int64") - 1),
            )


def weights(data: list[Tile], paired: bool) -> np.ndarray:
    n = 2 if paired else 3
    counts = np.zeros(n, dtype="int64")
    for t in data:
        labels = change_label(t.labels) if paired else t.labels
        counts += np.bincount(labels.ravel(), minlength=n + 1)[1:]
    if not counts.all():
        raise ValueError("Missing class in training split")
    result = 1 / np.sqrt(counts)
    return (result / result.min()).astype("float32")


def loss(logits: Tensor, y: Tensor, w: Tensor, paired: bool) -> Tensor:
    ce = F.cross_entropy(logits, y, ignore_index=-1, weight=w)
    if paired:
        score = logits.softmax(1)[:, 1] * (y >= 0)
        changed = (y == 1).float()
        dice = (2 * (score * changed).sum() + 1) / (score.sum() + changed.sum() + 1)
        return ce + 0.3 * (1 - dice)
    return ce


class Network:
    def __init__(self, model: nn.Module, norm: Normalizer, paired: bool, device: str = "cpu"):
        self.model = model
        self.norm = norm
        self.paired = paired
        self.device = device

    @torch.inference_mode()
    def predict(self, batch: np.ndarray) -> np.ndarray:
        x = torch.from_numpy(normalize(self.norm, batch, self.paired)).to(self.device)
        return self.model(x).softmax(1).cpu().numpy()

    def predictor(self, stride: int = PATCH // 2) -> Predictor:
        self.model.eval()
        return lambda x: sliding(
            x, self.predict, 2 if self.paired else 3, stride=stride, batch=BATCH
        )


def evaluate(data: list[Tile], network: Network, stride: int, cutoff: float | None = None) -> dict:
    predictor = network.predictor(stride)
    if not network.paired:
        return assess(data, predictor)
    truth, prob = change_arrays(data, predictor)
    if cutoff is None:
        cutoff, _ = threshold_on_validation(truth, prob)
    report = score_change(truth, prob, cutoff)
    report["blocks"] = {
        t.name: score_change(y, p, cutoff) for t, y, p in zip(data, truth, prob, strict=True)
    }
    return report


def load_network(name: str, norm: Normalizer, file: Path, device: str = "cpu") -> Network:
    model = create(name, len(FEATURES))
    model.load_state_dict(load_file(file, device="cpu"), strict=True)
    model.to(device).eval()
    return Network(model, norm, name == "siamese", device)


def run(
    home: Path,
    model_dir: Path,
    report_dir: Path,
    name: str,
    epochs: int = 12,
    threads: int = 2,
    device: str = "cpu",
) -> dict:
    if epochs < 1 or not 1 <= threads <= 16 or device not in ("cuda", "cpu"):
        raise ValueError("Check epochs, thread count and device")
    if device == "cuda" and not torch.cuda.is_available():
        raise ValueError("CUDA requested but unavailable")
    start = perf_counter()
    torch.set_num_threads(threads)
    torch.manual_seed(SEED)
    if device == "cpu":
        torch.use_deterministic_algorithms(True)
    rng = np.random.default_rng(SEED)
    root, meta = archive(home)
    training = load_split(root, "train")
    validation = load_split(root, "validation")
    norm = Normalizer.fit(training)
    paired = name == "siamese"
    model = create(name, len(FEATURES)).to(device)
    network = Network(model, norm, paired, device)
    nparams = sum(p.numel() for p in model.parameters())
    print(name, nparams, "parameters", len(training), "training cores", flush=True)
    w = torch.from_numpy(weights(training, paired)).to(device)
    initial = 0.0015 if name == "segformer" else 0.0025
    opt = torch.optim.AdamW(model.parameters(), lr=initial, weight_decay=0.001)
    schedule = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=epochs, eta_min=initial * 0.1)
    best = -1.0
    selected = 0
    state = {}
    history = []
    for epoch in range(1, epochs + 1):
        tic = perf_counter()
        model.train()
        train_loss = []
        for x, y in batches(training, norm, rng, paired):
            opt.zero_grad(set_to_none=True)
            error = loss(model(x.to(device)), y.to(device), w, paired)
            if not torch.isfinite(error):
                raise ValueError("Non-finite segmentation loss")
            error.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 2.0)
            opt.step()
            train_loss.append(float(error.detach().cpu()))
        report = evaluate(validation, network, PATCH)
        metric = report["classes"]["changed"]["f1"] if paired else report["pooled"]["mean_iou"]
        history.append(
            {
                "epoch": epoch,
                "loss": float(np.mean(train_loss)),
                "batches": len(train_loss),
                "seconds": perf_counter() - tic,
                "validation": metric,
                "lr": schedule.get_last_lr()[0],
            }
        )
        print(
            name,
            epoch,
            round(history[-1]["loss"], 4),
            round(metric, 5),
            round(history[-1]["seconds"], 2),
            "seconds",
            flush=True,
        )
        schedule.step()
        if metric > best:
            best = metric
            selected = epoch
            state = {
                k: v.detach().cpu().contiguous().clone() for k, v in model.state_dict().items()
            }
        elif epoch - selected >= 4:
            break
    del training
    gc.collect()
    model.load_state_dict(state)
    model.eval()
    weight_path = model_dir / (name + ".safetensors")
    with staged(weight_path) as tmp:
        save_file(state, str(tmp), metadata={"architecture": name, "split": version(meta)})
    probe = validation[0].raw[..., :PATCH, :PATCH]
    if paired:
        probe = probe.reshape(1, -1, PATCH, PATCH)
    restored = load_network(name, norm, weight_path, device)
    diff = float(np.max(np.abs(network.predict(probe) - restored.predict(probe))))
    if diff > 1e-5:
        raise ValueError("Stored network predictions changed")
    print(name, "selected", selected, "evaluating stitched validation", flush=True)
    val = evaluate(validation, restored, PATCH // 2)
    del validation
    gc.collect()
    held = evaluate(load_split(root, "test"), restored, PATCH // 2, cutoff=val.get("cut"))
    result = {
        "name": name,
        "task": "paired change" if paired else "land cover",
        "archive": meta["id"],
        "split": version(meta),
        "seed": SEED,
        "parameters": nparams,
        "device": device,
        "library": str(torch.__version__),
        "threads": threads,
        "normalization": asdict(norm),
        "class_weights": w.tolist(),
        "batch": BATCH,
        "patch": PATCH,
        "stride": PATCH // 2,
        "configured_epochs": epochs,
        "epochs": history,
        "selected": selected,
        "criterion": "changed F1" if paired else "mean IoU",
        "validation": val,
        "test": held,
        "artifact_bytes": weight_path.stat().st_size,
        "sha256": checksum(weight_path),
        "maximum_reload_error": diff,
        "seconds": perf_counter() - start,
    }
    write_json(report_dir / (name + ".json"), result)
    print(
        name,
        "test",
        held["classes"]["changed"]["f1"] if paired else held["pooled"]["mean_iou"],
        flush=True,
    )
    return result
