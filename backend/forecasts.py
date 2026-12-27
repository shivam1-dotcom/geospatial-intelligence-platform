"""Per-horizon lazy array reads and conditional split-conformal bounds."""

from functools import lru_cache
from pathlib import Path

import numpy as np

from geomind.io import checksum, read_json


class Forecasts:
    def __init__(self, home: Path, meta: dict):
        self.home = home
        self.matrix = lru_cache(maxsize=8)(self._read)
        path = home / "forecast.json"
        self.info = read_json(path) if path.exists() else None
        self.start = meta["test_start"]
        self.shape = (meta["bins"] - self.start, len(meta["zone_ids"]))
        if self.info:
            if self.info["dataset"] != meta["dataset"]:
                raise ValueError("Forecasts do not belong to this snapshot")
            for file, digest in self.info["files"].items():
                if Path(file).name != file or checksum(home / file) != digest:
                    raise ValueError("Corrupt prediction artifact")

    def resolve(self, index: int, horizon: int, model: str | None = None) -> str | None:
        if not self.info or str(horizon) not in self.info["horizons"]:
            return None
        config = self.info["horizons"][str(horizon)]
        name = model or config["champion"]
        if name not in config["test"]:
            raise ValueError("Unknown model for this horizon")
        if index < self.start:
            return None
        return name

    def _read(self, horizon: int, name: str) -> np.ndarray:
        with np.load(self.home / f"replay-{horizon}.npz", allow_pickle=False) as archive:
            values = archive[name]
        if values.shape != self.shape:
            raise ValueError("Prediction dimensions differ from the panel")
        values.flags.writeable = False
        return values

    def at(self, index: int, horizon: int, name: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        if (
            self.resolve(index, horizon, name) is None
            or not self.info
            or index >= self.start + self.shape[0]
        ):
            raise ValueError("Forecast outside the holdout period")
        p = self.matrix(horizon, name)[index - self.start]
        cal = self.info["horizons"][str(horizon)]["calibration"][name]
        q = np.take(cal["widths"], np.digitize(p, self.info["edges"]))
        return p, np.maximum(0, p - q), p + q
