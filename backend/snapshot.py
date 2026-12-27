"""Immutable, process-local analytical view. Handles missing values before aggregation."""

import gzip
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import shapely
from shapely.geometry import shape

from backend.forecasts import Forecasts
from geomind.config import NY
from geomind.io import checksum, read_json


def numbers(array: np.ndarray) -> list:
    a = np.asarray(array, dtype="float64")
    result = a.round(2).astype(object)
    result[~np.isfinite(a)] = None
    return result.tolist()


def sums(matrix: np.ndarray, horizon: int) -> np.ndarray:
    """Forward window totals. Preserve incomplete windows as missing."""
    if horizon == 1:
        return matrix
    output = np.full(matrix.shape, np.nan, dtype="float32")
    output[: len(matrix) - horizon + 1] = np.lib.stride_tricks.sliding_window_view(
        matrix, horizon, axis=0
    ).sum(axis=-1)
    return output


class Snapshot:
    def __init__(self, path: Path):
        self.path = path
        self.meta = read_json(path / "snapshot.json")
        self.verify(self.meta)
        self.first = datetime.fromisoformat(self.meta["start_utc"]).astimezone(UTC)
        self.features = json.loads(gzip.decompress((path / "zones.geojson.gz").read_bytes()))[
            "features"
        ]
        self.zones = [f["properties"] for f in self.features]
        self.ids = [r["zone_id"] for r in self.zones]
        self.lookup = {v: i for i, v in enumerate(self.ids)}
        if self.meta["zone_ids"] != self.ids:
            raise ValueError("Invalid snapshot geography")
        self.precise = "analysis.parquet" in self.meta["files"]
        if self.precise:
            import pyarrow.parquet as pq

            table = pq.read_table(path / "analysis.parquet", use_threads=False)
            if table["zone_id"].to_pylist() != self.ids:
                raise ValueError("Invalid analytical zone order")
            self.geometries = shapely.from_wkb(table["geometry"].to_pylist())
            self.anchors = np.column_stack([table["lon"].to_numpy(), table["lat"].to_numpy()])
            if not (
                shapely.is_valid(self.geometries).all()
                and shapely.covers(self.geometries, shapely.points(self.anchors)).all()
            ):
                raise ValueError("Invalid analytical geography")
        else:
            self.geometries = np.array([shape(f["geometry"]) for f in self.features])
            self.anchors = np.array([[s["lon"], s["lat"]] for s in self.zones])
        with np.load(path / "history.npz", allow_pickle=False) as archive:
            self.pickups = archive["pickups"].astype("float32")
            self.arrivals = archive["arrivals"].astype("float32")
        for values in (self.pickups, self.arrivals):
            if values.shape != (self.meta["bins"], len(self.ids)):
                raise ValueError("Incompatible snapshot dimensions")
            values[values < 0] = np.nan
            values.flags.writeable = False
        self.flows = read_json(path / "flows.json")
        self.training_flows = read_json(path / "train_flows.json")
        self.forecasts = Forecasts(path, self.meta)

    def verify(self, meta: dict) -> None:
        for name, digest in meta["files"].items():
            if Path(name).name != name or checksum(self.path / name) != digest:
                raise ValueError(f"Broken snapshot file {name}")

    def stamp(self, index: int) -> str:
        return (self.first + timedelta(minutes=15 * int(index))).astimezone(NY).isoformat()

    def check(self, index: int, horizon: int) -> int:
        if horizon not in (15, 30, 60) or index < 0 or index + horizon // 15 > len(self.pickups):
            raise ValueError("Time outside study or invalid horizon")
        return horizon // 15

    def keys(self, requested: list[int] | None) -> list[int]:
        if not requested:
            return list(range(len(self.ids)))
        if len(set(requested)) != len(requested) or any(
            key not in self.lookup for key in requested
        ):
            raise ValueError("Unknown or repeated zone ID")
        return [self.lookup[key] for key in requested]

    def actual(self, index: int, horizon: int) -> np.ndarray:
        n = self.check(index, horizon)
        return self.pickups[index : index + n].sum(axis=0)

    def frame(self, index: int, horizon: int, model: str | None = None) -> dict:
        n = self.check(index, horizon)
        values = self.actual(index, horizon)
        prior = self.actual(index - n, horizon) if index >= n else np.full_like(values, np.nan)
        name = self.forecasts.resolve(index, horizon, model)
        forecast, lower, upper = (
            (numbers(arr) for arr in self.forecasts.at(index, horizon, name))
            if name
            else (None, None, None)
        )
        return {
            "index": index,
            "issue": self.stamp(index),
            "end": self.stamp(index + n),
            "horizon": horizon,
            "actual": numbers(values),
            "previous": numbers(prior),
            "arrivals": numbers(self.arrivals[index : index + n].sum(axis=0)),
            "model": name,
            "forecast": forecast,
            "lower": lower,
            "upper": upper,
        }

    def trend(
        self, index: int, horizon: int, ids: list[int] | None = None, model: str | None = None
    ) -> dict:
        n = self.check(index, horizon)
        local = datetime.fromisoformat(self.stamp(index))
        start = (local.replace(hour=0, minute=0, second=0, tzinfo=NY)).astimezone(UTC)
        stop = (
            datetime.combine(local.date() + timedelta(days=1), datetime.min.time(), tzinfo=NY)
        ).astimezone(UTC)
        a = int((start - self.first).total_seconds() / 900)
        length = int((stop - start).total_seconds() / 900)
        keys = self.keys(ids)
        series = self.pickups[a : a + length + n - 1, :][:, keys].sum(axis=1)
        name = self.forecasts.resolve(index, horizon, model)
        comparison = None
        if name:
            start_idx = a - self.forecasts.start
            preds = self.forecasts.matrix(horizon, name)[start_idx : start_idx + length, :][:, keys]
            comparison = numbers(preds.astype(float).sum(axis=1))
        return {
            "start": a,
            "length": length,
            "times": [self.stamp(i) for i in range(a, a + length)],
            "actual": numbers(sums(series, n)[:length]),
            "forecast": comparison,
        }
