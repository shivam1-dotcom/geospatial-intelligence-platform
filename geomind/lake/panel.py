"""Dense, time-major study arrays. No raw trips are required after aggregation."""

from dataclasses import dataclass
from datetime import date

import geopandas as gpd
import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from geomind.config import NY, Settings, Study
from geomind.geospatial.zones import zone_path
from geomind.io import checksum, read_json


@dataclass(frozen=True)
class Panel:
    times: pd.DatetimeIndex
    zones: gpd.GeoDataFrame
    counts: np.ndarray
    arrivals: np.ndarray
    study: Study
    dataset: str

    def __post_init__(self) -> None:
        if (
            self.counts.shape != (len(self.times), len(self.zones))
            or self.arrivals.shape != self.counts.shape
        ):
            raise ValueError("Panel shape mismatch")
        if (
            self.times.tz is None
            or not self.times.is_unique
            or not (self.times[1:] - self.times[:-1] == pd.Timedelta(minutes=15)).all()
        ):
            raise ValueError("Expected a contiguous aware time axis")
        if not self.zones.zone_id.is_unique or (self.counts < 0).any():
            raise ValueError("Unknown zone key or negative pickup count")

    def offset(self, day: date) -> int:
        return int(self.times.searchsorted(pd.Timestamp(day, tz=NY)))

    @classmethod
    def read(cls, cfg: Settings) -> "Panel":
        meta = read_json(cfg.gold / "manifest.json")
        path = cfg.gold / "panel.parquet"
        if (
            checksum(path) != meta["files"][path.name]
            or checksum(zone_path(cfg.home)) != meta["zone_file"]
        ):
            raise ValueError("Dataset checksum failed. Rebuild gold.")
        if meta["study"] != cfg.study.model_dump(mode="json"):
            raise ValueError("Study changed. Rebuild gold.")
        zones = (
            gpd.read_parquet(zone_path(cfg.home))
            .set_index("zone_id")
            .loc[meta["zone_ids"]]
            .reset_index()
        )
        frame = pq.read_table(
            path, columns=["ts", "zone_id", "pickups", "arrivals"], use_threads=False
        )
        n = len(zones)
        shape = (-1, n)
        ts = frame["ts"].to_numpy().reshape(shape)
        keys = frame["zone_id"].to_numpy().reshape(shape)
        if not (ts == ts[:, :1]).all() or not (keys == zones.zone_id.to_numpy()).all():
            raise ValueError("Misaligned zone panel. Rebuild gold.")
        times = pd.DatetimeIndex(ts[:, 0]).tz_localize("UTC").tz_convert(NY)

        def matrix(name: str) -> np.ndarray:
            return frame[name].to_numpy().astype("float32").reshape(shape)

        return cls(times, zones, matrix("pickups"), matrix("arrivals"), cfg.study, meta["dataset"])
