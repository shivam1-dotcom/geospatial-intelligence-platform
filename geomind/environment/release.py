"""Verified offline inputs. No raster or training dependency at serving time."""

from datetime import date
from pathlib import Path

import numpy as np

from geomind.io import verify_bundle

FILES = (
    "tracts.npz",
    "daily.npz",
    "quality.npz",
    "outlook.npz",
    "heat.npz",
    "terrain.npz",
    "residual.npy",
    "sensors.json",
    "events.json.gz",
)
CENSUS = ("zones.json", "weights.parquet", "land.geojson.gz")
PARKS = ("parks.geojson.gz", "proximity.npz")


def load_arrays(path: Path) -> dict[str, np.ndarray]:
    with np.load(path, allow_pickle=False) as data:
        arrays = dict(data)
    for a in arrays.values():
        a.flags.writeable = False
    return arrays


def verify_release(root: Path, census: Path, parks: Path) -> tuple[dict, dict]:
    meta = verify_bundle(root, FILES)
    tract = verify_bundle(census, CENSUS)
    park = verify_bundle(parks, PARKS)
    if (
        meta["census"] != tract["id"]
        or meta["parks"] != park["id"]
        or tract["source_id"] != park["census"]
    ):
        raise ValueError("Environmental study requires matching census and park releases")
    return meta, park


def check_order(geoid: np.ndarray, *others: np.ndarray) -> None:
    if (
        geoid.ndim != 1
        or len(geoid) == 0
        or len(np.unique(geoid)) != len(geoid)
        or any(not np.array_equal(order, geoid) for order in others)
    ):
        raise ValueError("Inconsistent census tract order")


def verify_panel(
    panel: dict[str, np.ndarray], keys: tuple[str, ...], size: tuple[int, int]
) -> None:
    data = [panel[key] for key in keys]
    if any(a.shape != size or np.isinf(a).any() for a in data):
        raise ValueError("Invalid measurement shape or value")
    _, point, low, high, *rest = data
    valid = np.isfinite(point)
    if (
        any(not np.array_equal(np.isfinite(a), valid) for a in (low, high, *rest))
        or np.any(low > point)
        or np.any(point > high)
        or any(np.any((p < 0) | (p > 1)) for p in rest)
    ):
        raise ValueError("Inconsistent probability or interval support")


def verify_panels(meta: dict, daily: dict, outlook: dict, flags: dict) -> None:
    dates = date.fromisoformat
    n = (dates(meta["last"]) - dates(meta["first"])).days + 1
    config = meta["outlook"]
    days = (dates(config["last"]) - dates(config["first"])).days + 1
    before = (dates(meta["daily"]["boundary_dates"][-1]) - dates(meta["first"])).days
    for target, flag in (("pm25", "hours"), ("precip_mm", "trace")):
        size = (n, len(meta["daily"]["stations"][target]))
        names = ["observed", "forecast", "lower", "upper"]
        if flag == "trace":
            names.append("probability")
        keys = tuple(f"{target}_{name}" for name in names)
        verify_panel(daily, keys, size)
        if np.isfinite(daily[keys[1]][:before]).any() or not np.array_equal(
            np.isfinite(daily[keys[0]]), np.isfinite(flags[flag])
        ):
            raise ValueError("Invalid test window or daily measurement flag")
    if np.any((flags["hours"] < 18) | (flags["hours"] > 24)) or np.any(
        np.isfinite(flags["trace"]) & ~np.isin(flags["trace"], [0, 1])
    ):
        raise ValueError("Invalid quality flag values")
    verify_panel(
        outlook,
        ("observed", "estimate", "lower", "upper", "probability"),
        (days, len(config["stations"])),
    )
    if not np.allclose(outlook["mean"], (outlook["gfs"] + outlook["ifs"]) / 2, equal_nan=True):
        raise ValueError("Archived weather-model means differ")
