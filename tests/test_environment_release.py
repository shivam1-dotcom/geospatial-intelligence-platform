import gzip
import json
import shutil
from pathlib import Path

import numpy as np
import pytest

from geomind.environment.release import (
    check_order,
    load_arrays,
    verify_panel,
    verify_panels,
    verify_release,
)
from geomind.io import fingerprint, read_json, write_json

SAMPLE = Path("data/sample")
ROOT = SAMPLE / "environment"
CENSUS = SAMPLE / "census"
PARKS = SAMPLE / "osm-nyc" / "parks"


def test_verified_orders_population_and_all_events():
    meta, park = verify_release(ROOT, CENSUS, PARKS)
    order = load_arrays(ROOT / "tracts.npz")
    check_order(
        order["geoid"],
        load_arrays(ROOT / "heat.npz")["geoid"],
        load_arrays(ROOT / "terrain.npz")["geoid"],
        load_arrays(PARKS / "proximity.npz")["geoid"],
    )
    assert meta["tracts"] == len(order["geoid"]) == park["tracts"]
    assert int(order["population"].sum()) == park["people"]
    with gzip.open(ROOT / "events.json.gz") as src:
        events = json.load(src)
    rows = read_json(ROOT / "sensors.json")
    assert len(rows) == len(events)
    for site in rows:
        data = events[site["id"]]
        for i, year in enumerate(("2023", "2024")):
            peaks = [e["peak_inches"] for e in data if e["start"].startswith(year)]
            assert site["count"][i] == len(peaks)
            assert site["peak"][i] == max(peaks, default=None)


def test_read_only_arrays_and_station_quality():
    meta, _ = verify_release(ROOT, CENSUS, PARKS)
    daily = load_arrays(ROOT / "daily.npz")
    outlook = load_arrays(ROOT / "outlook.npz")
    flags = load_arrays(ROOT / "quality.npz")
    verify_panels(meta, daily, outlook, flags)
    with pytest.raises(ValueError):
        daily["pm25_forecast"][0, 0] = 100
    with pytest.raises(ValueError, match="means"):
        verify_panels(meta, daily, {**outlook, "gfs": outlook["gfs"] + 1}, flags)
    with pytest.raises(ValueError, match="quality"):
        verify_panels(meta, daily, outlook, {**flags, "hours": flags["hours"] + 24})
    with pytest.raises(ValueError, match="test window"):
        verify_panels(meta, daily, outlook, {**flags, "trace": np.zeros_like(flags["trace"])})


@pytest.mark.parametrize("order", [[], ["a", "a"], ["b", "a"]])
def test_order_errors(order):
    with pytest.raises(ValueError):
        check_order(np.array(order), np.array(["a", "b"]))


def test_reject_forecast_shape_and_support():
    good = {
        name: np.array([[v, np.nan]]) for name, v in zip("oplhq", [3, 4, 2, 5, 0.5], strict=True)
    }
    keys = tuple(good)
    verify_panel(good, keys, (1, 2))
    with pytest.raises(ValueError):
        verify_panel(good, keys, (2, 1))
    for key, entry in (("l", 6), ("q", 1.1), ("h", np.nan), ("o", np.inf)):
        with pytest.raises(ValueError):
            verify_panel({**good, key: np.array([[entry, np.nan]])}, keys, (1, 2))


def test_detect_changed_file_and_mixed_releases(tmp_path):
    copy = tmp_path / "release"
    shutil.copytree(ROOT, copy)
    meta = read_json(copy / "manifest.json")
    meta.pop("id")
    meta["parks"] = "different version"
    write_json(copy / "manifest.json", {**meta, "id": fingerprint(meta)})
    with pytest.raises(ValueError, match="matching"):
        verify_release(copy, CENSUS, PARKS)
    with (copy / "terrain.npz").open("ab") as f:
        f.write(b"changed")
    with pytest.raises(ValueError, match="Integrity"):
        verify_release(copy, CENSUS, PARKS)
