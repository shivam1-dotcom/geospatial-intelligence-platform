from datetime import datetime
from pathlib import Path

import geopandas as gpd
import httpx
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from shapely.geometry import Point, Polygon, box

from geomind.geospatial.zones import NY_METRIC, polygons_only, prepare_zones
from geomind.ingestion.registry import acquire, resolve
from geomind.ingestion.tlc import LOOKUP, columns, inspect_lookup, inspect_trips, trip_source


def test_retry_refresh_cache_and_tamper(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    content = [b"one", b"two"]
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url)
        return httpx.Response(503 if len(calls) == 1 else 200, content=content[0])

    monkeypatch.setattr("time.sleep", lambda _: None)
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:

        def fetch(refresh: bool = False) -> dict:
            return acquire(tmp_path, LOOKUP, lambda p: {"rows": 1}, client, refresh=refresh)

        initial = fetch()
        old = resolve(tmp_path, LOOKUP)
        assert initial == fetch() and len(calls) == 2
        content.pop(0)
        assert fetch(True)["sha256"] != initial["sha256"]
        assert old.read_bytes() == b"one"
        with pytest.raises(ValueError):
            acquire(tmp_path, LOOKUP, inspect_lookup, client, refresh=True)
        path = resolve(tmp_path, LOOKUP)
        assert path.read_bytes() == b"two"
        path.write_bytes(b"bad")
        with pytest.raises(ValueError, match="Integrity"):
            fetch()


def test_schema(tmp_path: Path) -> None:
    file = tmp_path / "test.parquet"
    data = {
        k: [v]
        for k, v in zip(
            columns("yellow").values(),
            [datetime(2024, 1, 1), datetime(2024, 1, 2), 1, 3, 4.0, 6.0],
            strict=True,
        )
    }
    pq.write_table(pa.table(data), file)
    assert inspect_trips(file)["rows"] == 1
    for bad in ({"PULocationID": ["1"]}, {"tpep_dropoff_datetime": ["yesterday"]}):
        pq.write_table(pa.table(data | bad), file)
        with pytest.raises(ValueError, match="Unexpected"):
            inspect_trips(file)
    with pytest.raises(ValueError, match="Missing"):
        inspect_trips(file, "green")
    assert columns("fhvhv")["fare"] == "base_passenger_fare"
    with pytest.raises(ValueError):
        trip_source("2024-15")


def test_repair_crs_and_areas() -> None:
    bowtie = Polygon([(0, 0), (2, 2), (2, 0), (0, 2), (0, 0)])
    assert polygons_only(bowtie).area == 2
    with pytest.raises(ValueError):
        polygons_only(Point(0, 0))
    raw = gpd.GeoDataFrame(
        {"LocationID": [1, 1]},
        geometry=[box(585000, 4500000, 585100, 4500100), box(585100, 4500000, 585200, 4500100)],
    )
    keys = pd.DataFrame({"LocationID": [1], "Zone": ["A"], "Borough": ["test"]})
    with pytest.raises(ValueError, match="CRS"):
        prepare_zones(raw, keys)
    z = prepare_zones(raw.set_crs(NY_METRIC), keys)
    assert z.area_km2.tolist() == pytest.approx([0.02])
    assert -75 < z.lon.iloc[0] < -73
    assert z.crs.to_epsg() == NY_METRIC
