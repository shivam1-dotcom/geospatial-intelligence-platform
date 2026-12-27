"""Read versioned public releases. All preparation is outside the measured kernels."""

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

SAMPLE = Path("data/sample")
TRAIN_SIZES = (8192, 65536, 262144)
SIZES = {
    "group": (65536, 524288, 4594084),
    "trailing": (256, 2048, 17468),
    "nearest": (4096, 32768, 104035),
    **dict.fromkeys(("ridge", "boost", "mlp"), TRAIN_SIZES),
}
SEED = 42
TEST_SIZE = 32768
FEATURES = (
    "latest_pickups",
    "latest_arrivals",
    "past_hour",
    "same_time_day",
    "same_time_week",
    "lon",
    "lat",
    "sin_clock",
    "cos_clock",
    "sin_week",
    "cos_week",
    "weekend",
)


def file_hash(file: Path) -> str:
    with file.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def array_hash(*arrays: np.ndarray) -> str:
    h = hashlib.sha256()
    for value in arrays:
        a = np.ascontiguousarray(value)
        if a.dtype.hasobject:
            raise TypeError("Only numeric inputs are allowed")
        h.update(str((a.shape, a.dtype.str)).encode())
        h.update(memoryview(a).cast("B"))
    return h.hexdigest()


def verify(root: Path, manifest: dict, name: str) -> Path:
    path = root / name
    if file_hash(path) != manifest["files"][name]:
        raise ValueError(f"Changed source {name}")
    return path


@dataclass(frozen=True)
class Inputs:
    release: str
    arrays: tuple[np.ndarray, ...]
    size: int

    def digest(self) -> str:
        return array_hash(*self.arrays)


def street_data(root: Path) -> tuple[str, np.ndarray, np.ndarray]:
    net = json.loads((root / "network.json").read_text())
    manifest = json.loads((root / "sites/manifest.json").read_text())
    if manifest["network"] != net["id"]:
        raise ValueError("Road network and candidate releases differ")
    points = json.loads(verify(root / "sites", manifest, "candidates.json").read_text())
    with np.load(verify(root, net, "roads.npz"), allow_pickle=False) as f:
        nodes = np.column_stack([f["x"], f["y"]]).astype("float64") / 1e7
    sites = np.asarray([p["point"] for p in points], dtype="float64")
    if (
        nodes.shape != (net["nodes"], 2)
        or sites.shape != (40, 2)
        or not np.allclose(nodes[[p["node"] for p in points]], sites, rtol=0, atol=1e-7)
    ):
        raise ValueError("Inconsistent site coordinates")
    if not (
        np.isfinite(nodes).all()
        and (np.abs(nodes[:, 1]) <= 90).all()
        and (np.abs(nodes[:, 0]) <= 180).all()
    ):
        raise ValueError("Invalid junction coordinates")
    order = np.random.default_rng(SEED).permutation(len(nodes))
    # BallTree's haversine API, like the exhaustive kernels, expects lat/lon in radians.
    return (
        net["id"] + "/" + manifest["id"],
        np.radians(nodes[order, ::-1]).copy(),
        np.radians(sites[:, ::-1]).copy(),
    )


class History:
    def __init__(self, root: Path):
        self.meta = json.loads((root / "snapshot.json").read_text())
        self.id = self.meta["dataset"]
        self.root = root
        with np.load(verify(root, self.meta, "history.npz"), allow_pickle=False) as raw:
            self.pickups = raw["pickups"]
            self.arrivals = raw["arrivals"]
        expected = (self.meta["bins"], len(self.meta["zone_ids"]))
        for a in (self.pickups, self.arrivals):
            if a.shape != expected or a.dtype.kind != "i" or a.min() < 0:
                raise ValueError("Complete observed histories are required")
        if self.pickups.sum() != self.meta["total"] or self.meta["minutes"] != 15:
            raise ValueError("Unexpected pickup release")
        self.times = pd.date_range(
            pd.Timestamp(self.meta["start_utc"]), periods=expected[0], freq="15min"
        ).tz_convert(self.meta["timezone"])

    def grouping(self, n: int) -> Inputs:
        t, z = self.pickups.shape
        if n > t * z:
            raise ValueError("Sample exceeds support")
        # Prefix of the same permutation for all engines and problem sizes.
        order = np.random.default_rng(SEED).permutation(t * z)[:n]
        time, zone = np.divmod(order, z)
        days = self.times.dayofyear.to_numpy(dtype="int16")
        if len(set(self.times.year)) != 1:
            raise ValueError("Grouping uses day of year for one calendar year")
        key = (
            days[time].astype("int32") * 512
            + np.asarray(self.meta["zone_ids"], dtype="int32")[zone]
        )
        if np.max(self.meta["zone_ids"]) >= 512:
            raise ValueError("Invalid packed zone key")
        return Inputs(
            self.id,
            (
                key,
                self.pickups.ravel()[order].astype("int64"),
                self.arrivals.ravel()[order].astype("int64"),
            ),
            n,
        )

    def features(
        self, t: np.ndarray, z: np.ndarray, coords: np.ndarray
    ) -> tuple[np.ndarray, np.ndarray]:
        if t.min() < 7 * 96 or t.max() >= len(self.pickups):
            raise ValueError("Need one previous week and complete labels")
        # A row indexed t covers [t,t+15m). At t, the newest usable row is t-2.
        p = self.pickups
        stamps = self.times[t]
        clock = 2 * np.pi * (stamps.hour * 60 + stamps.minute) / 1440.0
        week = 2 * np.pi * stamps.dayofweek / 7.0
        hour = sum(p[t - lag, z].astype("float64") for lag in (2, 3, 4, 5))
        x = np.column_stack(
            (
                p[t - 2, z],
                self.arrivals[t - 2, z],
                hour,
                p[t - 96, z],
                p[t - 7 * 96, z],
                coords[z],
                np.sin(clock),
                np.cos(clock),
                np.sin(week),
                np.cos(week),
                stamps.dayofweek >= 5,
            )
        ).astype("float64")
        return x, p[t, z].astype("float64")

    def training(self, n: int, test_size: int = TEST_SIZE) -> Inputs:
        import pyarrow.parquet as pq

        if self.meta["period"]["availability_lag_bins"] != 1:
            raise ValueError("This benchmark assumes a one-quarter lag")
        t, z = self.pickups.shape
        valid = int(
            self.times.searchsorted(
                pd.Timestamp(self.meta["period"]["validation"], tz=self.meta["timezone"])
            )
        )
        test = self.meta["test_start"]
        coords = pq.read_table(
            verify(self.root, self.meta, "analysis.parquet"),
            columns=["zone_id", "lon", "lat"],
            use_threads=False,
        )
        if coords["zone_id"].to_pylist() != self.meta["zone_ids"] or not 7 * 96 < valid < test < t:
            raise ValueError("Incompatible model support")
        points = np.column_stack((coords["lon"].to_numpy(), coords["lat"].to_numpy()))

        def rows(start: int, stop: int, limit: int, seed: int):
            size = (stop - start) * z
            maximum = min(size, max(TRAIN_SIZES) if start < test else TEST_SIZE)
            if not 0 < limit <= maximum:
                raise ValueError("Sample exceeds support")
            # Sample a common set then shuffle before taking nested prefixes.
            rng = np.random.default_rng(seed)
            pool = rng.choice(size, size=maximum, replace=False, shuffle=True)
            time, zone = np.divmod(pool[:limit], z)
            return self.features(time + start, zone, points)

        x, y = rows(7 * 96, valid, n, SEED)
        query, target = rows(test, t, test_size, SEED + 1)
        center, scale = x.mean(axis=0), x.std(axis=0)
        scale[scale == 0] = 1
        return Inputs(self.id, ((x - center) / scale, y, (query - center) / scale, target), n)


def prepare(task: str, n: int, root: Path = SAMPLE) -> Inputs:
    if n < 1 or task not in SIZES:
        raise ValueError("Invalid input size or task")
    if task == "nearest":
        release, nodes, sites = street_data(root / "osm-nyc")
        if n > len(nodes):
            raise ValueError("Sample exceeds junctions")
        return Inputs(release, (nodes[:n], sites), n)
    history = History(root / "nyc")
    if task == "group":
        return history.grouping(n)
    if task == "trailing":
        if n < 4 or n > len(history.pickups):
            raise ValueError("Need complete windows")
        return Inputs(history.id, (history.pickups[:n].copy(),), n)
    return history.training(n)
