"""History-only features shared by link models and retrospective traffic diagnostics."""

from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from geomind.io import checksum, fingerprint, read_json
from geomind.traffic.prepare import BINS, START, TEST, TRAIN

WARMUP = 7 * 96
STEPS = 8


@dataclass(frozen=True)
class Panel:
    seconds: np.ndarray
    speed: np.ndarray
    n: np.ndarray
    matrix: np.ndarray

    def __post_init__(self) -> None:
        size = self.seconds.shape
        if self.seconds.ndim != 2 or self.speed.shape != size or self.n.shape != size:
            raise ValueError("Invalid link-time dimensions")
        for array in (self.seconds, self.speed):
            if not np.array_equal(np.isfinite(array), self.n > 0) or np.any(array[self.n > 0] <= 0):
                raise ValueError("Invalid missingness or sign")
        w = self.matrix
        if (
            w.shape != (size[1], size[1])
            or not np.isfinite(w).all()
            or (w < 0).any()
            or w.diagonal().any()
            or not np.all(np.isclose(w.sum(axis=1), 1) | (w.sum(axis=1) == 0))
        ):
            raise ValueError("Invalid operator")


def load(root: Path) -> tuple[Panel, list[dict], dict]:
    manifest = read_json(root / "manifest.json")
    if manifest["id"] != fingerprint({k: v for k, v in manifest.items() if k != "id"}):
        raise ValueError("Traffic manifest corrupt")
    for name in ("links.json", "recorders.parquet", "panel.npz"):
        if checksum(root / name) != manifest["files"][name]:
            raise ValueError(f"Integrity check failed for {name}")
    with np.load(root / "panel.npz", allow_pickle=False) as arrays:
        panel = Panel(**dict(arrays))
    links = read_json(root / "links.json")
    if (
        panel.seconds.shape != (BINS, len(links))
        or manifest["train_until"] != TRAIN
        or manifest["test_from"] != TEST
        or manifest["start"] != START.isoformat()
    ):
        raise ValueError("Wrong traffic study")
    return panel, links, manifest


def lag(x: np.ndarray, steps: int = 1) -> np.ndarray:
    """Shift by complete windows only, without wrap-around."""
    if steps < 1:
        raise ValueError("Only past observations are available")
    result = np.zeros_like(x)
    result[steps:] = x[:-steps]
    return result


def pooled(x: np.ndarray, observed: np.ndarray, w: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Renormalize across observed neighbours and carry the mass as a support indicator."""
    mass = observed.astype("f") @ w.T
    total = np.where(observed, x, 0) @ w.T
    return np.divide(total, mass, where=mass > 0, out=np.zeros_like(total)), mass


@dataclass(frozen=True)
class Design:
    tabular: np.ndarray
    names: list[str]
    temporal: np.ndarray
    previous: np.ndarray
    valid: np.ndarray

    def target(self, panel: Panel) -> np.ndarray:
        # Relative change keeps gradients comparable on links of different lengths.
        return np.log(np.maximum(np.nan_to_num(panel.seconds), 1) / np.maximum(self.previous, 1))

    def restore(self, delta: np.ndarray) -> np.ndarray:
        if delta.shape != self.previous.shape or not np.isfinite(delta).all():
            raise ValueError("Invalid travel-time output")
        return np.clip(self.previous * np.exp(np.clip(delta, -6, 6)), 5, 3600)


def design(p: Panel) -> Design:
    t, links = p.seconds.shape
    bins = np.arange(t)

    def expand(v: np.ndarray) -> np.ndarray:
        return np.broadcast_to(v[:, None], (t, links)).astype("f")

    dow = (START.weekday() + bins // 96) % 7
    angle = bins * 2 * np.pi / 96
    clock = {
        "sin_time": expand(np.sin(angle)),
        "cos_time": expand(np.cos(angle)),
        "sin_day": expand(np.sin(dow * 2 * np.pi / 7)),
        "cos_day": expand(np.cos(dow * 2 * np.pi / 7)),
        "weekend": expand(dow >= 5),
    }
    observed = p.n > 0
    previous = lag(np.nan_to_num(p.seconds))
    valid = observed & lag(observed) & (bins[:, None] >= WARMUP)
    # Fixed units avoid learning even an imputation constant from a subsequent time bin.
    log_time = np.where(observed, np.log(np.maximum(p.seconds, 1) / 120), 0).astype("f")
    log_speed = np.where(observed, np.log(np.maximum(p.speed, 1) / 30), 0).astype("f")
    temporal = np.stack(
        [
            lag(log_time),
            lag(log_speed),
            lag(observed),
            lag(np.minimum(p.n / 3, 1)),
            clock["sin_time"],
            clock["cos_time"],
            clock["weekend"],
        ],
        axis=-1,
    ).astype("f")
    columns = dict(clock)
    for step in (1, 2, 4, 8, 96, 672):
        columns[f"travel_{step}"] = lag(log_time, step)
        columns[f"observed_{step}"] = lag(observed, step)
    columns["speed_1"] = lag(log_speed)
    columns["speed_2"] = lag(log_speed, 2)
    columns["reports_1"] = lag(p.n)
    for k in (4, 16):
        history = pd.DataFrame(p.seconds).shift().rolling(k, min_periods=1)
        for stat, y in (("mean", history.mean()), ("std", history.std(ddof=0))):
            columns[f"{stat}_{k}"] = np.log1p(y.fillna(0).to_numpy(dtype="f"))
    near, mass = pooled(log_speed, observed, p.matrix)
    columns["adj_speed_1"] = lag(near)
    columns["adj_speed_2"] = lag(near, 2)
    columns["adj_support_1"] = lag(mass)
    columns["adj_support_2"] = lag(mass, 2)
    return Design(
        np.stack(list(columns.values()), axis=-1).astype("f"),
        list(columns),
        temporal,
        previous,
        valid,
    )


def clock_key(t: int) -> np.ndarray:
    x = np.arange(t)
    return (x % 96) + 96 * (((x // 96 + START.weekday()) % 7) >= 5)


def typical(values: np.ndarray, train: int = TRAIN) -> tuple[np.ndarray, np.ndarray]:
    """Training-only weekday/weekend slot medians and Gaussian-consistent MADs."""
    if not 7 * 96 <= train <= len(values):
        raise ValueError("Need a training week")
    x = values[:train]
    key = clock_key(train)
    overall = np.nanmedian(x, axis=0)
    if not np.isfinite(overall).all():
        raise ValueError("Unobserved training series")
    frame = pd.DataFrame(x)
    med = frame.groupby(key).median().reindex(range(192)).to_numpy()
    med = np.where(np.isfinite(med), med, overall)
    deviation = (
        pd.DataFrame(np.abs(x - med[key])).groupby(key).median().reindex(range(192)).to_numpy()
    )
    return med, 1.4826 * np.nan_to_num(deviation)


def iso_at(t: int) -> str:
    return (START + timedelta(minutes=15 * int(t))).isoformat()
