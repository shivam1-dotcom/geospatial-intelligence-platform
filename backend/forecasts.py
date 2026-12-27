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
        self.challengers: dict[str, dict] = {}
        self.shape = (meta["bins"] - self.start, len(meta["zone_ids"]))
        if self.info:
            if self.info["dataset"] != meta["dataset"]:
                raise ValueError("Forecasts do not belong to this snapshot")
            for file, digest in self.info["files"].items():
                if Path(file).name != file or checksum(home / file) != digest:
                    raise ValueError("Corrupt prediction artifact")
            for name, file in (("stgcn", "challenger.json"), ("xgboost", "xgboost.json")):
                extra = home / file
                if not extra.is_file():
                    continue
                c = read_json(extra)
                if (
                    c["dataset"] != meta["dataset"]
                    or c["name"] != name
                    or c["file"] != f"replay-{name}.npz"
                    or c["start"] != self.start
                    or c["stop"] != meta["bins"] - (3 if name == "stgcn" else 0)
                    or checksum(home / c["file"]) != c["sha256"]
                ):
                    raise ValueError("Incompatible challenger forecast archive")
                self.challengers[c["name"]] = c
                self.info.setdefault("challengers", {})[name] = {
                    key: value for key, value in c.items() if key != "horizons"
                }
                for h, book in self.info["horizons"].items():
                    for key in ("test", "validation", "calibration"):
                        book[key][c["name"]] = c["horizons"][h][key]
                    if "segments" in c["horizons"][h]:
                        book.setdefault("segments", {})[name] = c["horizons"][h]["segments"]

    def run(self, name: str | None) -> dict:
        """Metadata for the actual predictor. Baselines share a single reference run."""
        if not self.info:
            raise ValueError("No published forecast experiment")
        return self.challengers.get(name or "", self.info)

    def resolve(self, index: int, horizon: int, model: str | None = None) -> str | None:
        if not self.info or str(horizon) not in self.info["horizons"]:
            return None
        config = self.info["horizons"][str(horizon)]
        name = model or config["champion"]
        if name not in config["test"]:
            raise ValueError("Unknown model for this horizon")
        if (
            index < self.start
            or index > self.start + self.shape[0] - horizon // 15
            or (name in self.challengers and index >= self.challengers[name]["stop"])
        ):
            return None
        return name

    def _read(self, horizon: int, name: str) -> np.ndarray:
        if name in self.challengers:
            c = self.challengers[name]
            with np.load(self.home / c["file"], allow_pickle=False) as archive:
                values = np.full(self.shape, np.nan, dtype="f")
                part = archive[str(horizon)]
                if (
                    part.shape
                    != (
                        min(c["stop"] - self.start, self.shape[0] + 1 - horizon // 15),
                        self.shape[1],
                    )
                    or not np.isfinite(part).all()
                    or (part < 0).any()
                ):
                    raise ValueError("Invalid challenger forecast")
                values[: len(part)] = part
        else:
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
