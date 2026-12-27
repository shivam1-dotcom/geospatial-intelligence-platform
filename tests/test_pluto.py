from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from pydantic import ValidationError
from pyproj import Transformer

from geomind.ingestion import pluto
from geomind.io import checksum, write_json
from geomind.sites.contracts import Allocation, Screen
from geomind.sites.service import Sites


def sample():
    return pd.DataFrame(
        {
            "landuse": ["06", "06", "06", "01", None, "06", "06"],
            "borough": "MN",
            "strgearea": [500, None, 0, 7000, 1200, 465, 380],
            "longitude": [-73.99] * 5 + [-73.99, -73.75],
            "latitude": [40.7] * 5 + [None, 40.7],
            "factryarea": 50.0,
            "retailarea": 0.0,
            "comarea": 500.0,
            "version": pd.Series(["23v3.1"] * 7, dtype="string"),
            "unrelated": "discard",
        }
    )


@pytest.mark.parametrize(
    ("column", "value"),
    [
        ("borough", "CA"),
        ("version", "23v2"),
        ("version", pd.NA),
        ("landuse", "99"),
        ("factryarea", np.inf),
        ("retailarea", -1.0),
    ],
)
def test_reject_unreviewed_lots(column, value):
    df = sample()
    df.loc[0, column] = value
    with pytest.raises(ValueError):
        pluto.clean(df)


def test_storage_context_uses_class_positive_area_and_radius(tmp_path):
    clean = pluto.clean(sample())
    assert list(clean) == list(pluto.COLUMNS) and len(clean) == 6
    root = tmp_path / "silver" / "pluto"
    root.mkdir(parents=True)
    file = root / "context.parquet"
    clean.to_parquet(file)
    write_json(
        root / "manifest.json",
        {"sha256": pluto.ZIP_SHA, "summary": {"derived_sha256": checksum(file)}},
    )
    xy = Transformer.from_crs(4326, 32618, always_xy=True).transform(-73.99, 40.7)
    rows, meta = pluto.context(tmp_path, np.array([xy, np.add(xy, 4000.0)]), 800)
    assert rows[0] == {
        "lots": 5,
        "industrial_lots": 3,
        "storage_lots": 1,
        "storage_sqft": 500,
        "factory_sqft": 150,
        "commercial_sqft": 2500,
        "retail_sqft": 0,
    }
    assert meta["eligible"] == 1 and rows[1]["storage_lots"] == 0
    file.write_text("changed")
    with pytest.raises(ValueError, match="changed"):
        pluto.context(tmp_path, np.array([xy]), 800)
    with pytest.raises(ValueError, match="archive"):
        pluto.inspect(file)


def test_warehouse_filter_covers_rank_map_and_allocation():
    s = Sites(Path("data/sample/osm-nyc/sites"), Path("data/sample/census"))
    ids = {r["id"] for r in s.candidates if r["land_use"]["storage_lots"] > 0}
    assert len(ids) == s.meta["pluto"]["eligible"] == 28
    assert set(s.context()["profiles"]["warehouse"]["eligible"]) == ids
    bad = next(iter(s.ids.keys() - ids))
    for method in ("weighted", "topsis"):
        screen = s.screen(Screen(business="warehouse", method=method))
        assert set(row["id"] for row in screen["sites"]) == ids
        assert "pickups" not in screen["criteria"]
        assert all(r["values"]["storage"] > 0 for r in screen["sites"])
    with pytest.raises(ValueError, match="No nearby"):
        s.layer("warehouse", [bad], 10)
    with pytest.raises(ValueError, match="required"):
        s.allocate(Allocation(business="warehouse", fixed=[bad]))
    with pytest.raises(ValidationError):
        Screen(business="warehouse", weights={"pickups": 2})
