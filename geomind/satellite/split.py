"""Spatial cores, paired observations and training-only feature statistics."""

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import rasterio as rio
from rasterio.windows import Window

from geomind.io import fingerprint, verify_bundle
from geomind.satellite.grid import FEATURES, NA, OPT_YEARS, H, grid
from geomind.satellite.prepare import CLASSES, FILES, UNITS

SEED = 42
SPLITS = ("train", "validation", "test")
LAYOUT = ("HTTV", "TVHT", "THVT", "VTTH")
ROLES = {"H": "test", "T": "train", "V": "validation"}
SIDE = H // 4
GAP = 32
CORE = SIDE - 2 * GAP
PATCH = 64


@dataclass(frozen=True)
class Area:
    name: str
    y: int
    x: int
    split: str

    @property
    def window(self) -> Window:
        return Window(self.x, self.y, CORE, CORE)


AREAS = tuple(
    Area(f"{i + 1}{chr(65 + j)}", i * SIDE + GAP, j * SIDE + GAP, ROLES[k])
    for i, row in enumerate(LAYOUT)
    for j, k in enumerate(row)
)


def split_mask() -> np.ndarray:
    grid_ids = np.zeros((H, H), dtype="uint8")
    for a in AREAS:
        rows, columns = a.window.toslices()
        target = grid_ids[rows, columns]
        if target.any() or target.shape != (CORE, CORE):
            raise ValueError("Overlapping or truncated cores")
        target[:] = SPLITS.index(a.split) + 1
    return grid_ids


def groups(role: str) -> tuple[Area, ...]:
    if role not in SPLITS:
        raise ValueError("Choose train, validation or test cores")
    return tuple(a for a in AREAS if a.split == role)


def archive(home: Path) -> tuple[Path, dict]:
    root = home / "silver" / "satellite"
    with rio.Env(GDAL_CACHEMAX=32 * 1024 * 1024):
        meta = verify_bundle(root, FILES)
    return root, meta


def specification(meta: dict) -> dict:
    return {
        "archive": meta["id"],
        "roles": ROLES,
        "layout": list(LAYOUT),
        "margin_pixels": GAP,
        "guard_metres": GAP * 40,
        "core": CORE,
        "features": list(FEATURES),
        "years": list(OPT_YEARS),
        "labels": list(CLASSES),
        "seed": SEED,
        "patch": PATCH,
    }


def version(meta: dict) -> str:
    return fingerprint(specification(meta))


def change_label(y: np.ndarray) -> np.ndarray:
    """0 unknown, 1 unchanged, 2 transition. Require labels on both dates."""
    a, b = y
    return np.where((a > 0) & (b > 0), 1 + (a != b), 0).astype("uint8")


@dataclass
class Tile:
    name: str
    raw: np.ndarray
    labels: np.ndarray
    source: np.ndarray

    def stats(self) -> dict:
        pairs = np.bincount((self.labels[0] * 4 + self.labels[1]).ravel(), minlength=16).reshape(
            4, 4
        )
        return {
            "name": self.name,
            "transition_with_missing": pairs.tolist(),
            "labeled_by_year": [int(np.count_nonzero(a)) for a in self.labels],
            "clear_both": int(np.count_nonzero(self.source.all(axis=0))),
            "changed": int((change_label(self.labels) == 2).sum()),
        }


def read_tile(root: Path, area: Area) -> Tile:
    shape = (2, CORE, CORE)
    x = np.empty((2, len(FEATURES), CORE, CORE), dtype="int16")
    labels = np.empty(shape, dtype="uint8")
    source = np.empty(shape, dtype="uint8")
    for i, year in enumerate(OPT_YEARS):
        for part, target in (("source", source), ("reference", labels), ("optical", x)):
            with rio.open(root / f"{part}-{year}.tif") as ds:
                if part == "optical":
                    if ds.descriptions != FEATURES or ds.scales != (1 / UNITS,) * len(FEATURES):
                        raise ValueError("Unexpected optical channels or scale")
                    target[i] = ds.read(window=area.window)
                else:
                    target[i] = ds.read(1, window=area.window)
    if (
        not np.array_equal(source > 0, (x[:, :6] != NA).all(axis=1))
        or source.max() > 2
        or labels.max() > 3
    ):
        raise ValueError("Invalid provenance or label cells")
    labels[source == 0] = 0
    return Tile(area.name, x, labels, source)


def load_split(root: Path, role: str) -> list[Tile]:
    with rio.Env(GDAL_CACHEMAX=16 * 1024 * 1024):
        return [read_tile(root, a) for a in groups(role)]


@dataclass(frozen=True)
class Normalizer:
    mean: tuple[float, ...]
    scale: tuple[float, ...]

    @classmethod
    def fit(cls, training: Sequence[Tile]) -> "Normalizer":
        if {a.name for a in training} != {a.name for a in groups("train")} or len(training) != len(
            groups("train")
        ):
            raise ValueError("Fit scaling on all training cores and no other cores")
        values = np.zeros((3, len(FEATURES)), dtype="float64")
        for t in training:
            for j in range(len(FEATURES)):
                v = t.raw[:, j]
                z = v[v != NA].astype("float64") / UNITS
                values[:, j] += np.array([len(z), z.sum(), (z * z).sum()])
        count, total, second = values
        if (count == 0).any():
            raise ValueError("Empty training channel")
        mean = total / count
        std = np.sqrt(np.maximum(second / count - mean**2, 1e-8))
        return cls(tuple(mean.tolist()), tuple(std.tolist()))

    def apply(self, raw: np.ndarray) -> np.ndarray:
        """Channels third from the right, optional date dimension. Impute with training means."""
        if (
            raw.ndim < 3
            or raw.shape[-3] != len(self.mean)
            or len(self.scale) != len(self.mean)
            or min(self.scale) <= 0
        ):
            raise ValueError("Invalid channel normalization")
        x = raw.astype("float32") / UNITS
        x -= np.asarray(self.mean, dtype="float32")[:, None, None]
        x /= np.asarray(self.scale, dtype="float32")[:, None, None]
        x[raw == NA] = 0
        return x


def describe(home: Path) -> dict:
    root, meta = archive(home)
    output = home / "gold" / "satellite" / "split.tif"
    split = split_mask()
    with grid(
        output,
        ["spatial_split"],
        categorical=True,
        legend="0 buffer, 1 train, 2 validation, 3 test",
    ) as dst:
        dst.write(split, 1)
    report = {}
    for role in SPLITS:
        rows = []
        for area in groups(role):
            tile = read_tile(root, area)
            rows.append(tile.stats())
        pair = np.array([r["transition_with_missing"] for r in rows]).sum(axis=0)
        report[role] = {
            "blocks": rows,
            "observations": sum(sum(r["labeled_by_year"]) for r in rows),
            "paired": int(pair[1:, 1:].sum()),
            "transitions": sum(r["changed"] for r in rows),
            "matrix_including_unknown": pair.tolist(),
        }
    return {
        "id": version(meta),
        "specification": specification(meta),
        "splits": report,
        "excluded_buffer": int((split == 0).sum()),
    }
