"""Run the park publication path on an isolated, deliberately overlapping OSM fixture."""

import gzip
import json
from dataclasses import replace
from pathlib import Path

import geopandas as gpd
import httpx
import numpy as np
import pytest
import shapely

from geomind.environment import parks
from geomind.ingestion.registry import acquire
from geomind.io import checksum, fingerprint, verify_bundle, write_json


def write_source(file: Path) -> None:
    # The first tract spans 0.01 degrees on both axes. The multipolygon
    # covers half, its lake removes 0.04, and a second park adds 0.2.
    nodes = []
    ways = []
    for index, (west, south, east, north) in enumerate(
        [(0, 0, 5, 10), (1, 2, 3, 4), (4, 0, 7, 10), (7, 0, 10, 10)]
    ):
        start = index * 4 + 1
        for i, (x, y) in enumerate([(west, south), (east, south), (east, north), (west, north)]):
            nodes.append(
                f'<node id="{start + i}" lat="{40.75 + y / 1000:.4f}" lon="{-73.99 + x / 1000:.4f}"/>'
            )
        ring = "".join(f'<nd ref="{start + i}"/>' for i in [0, 1, 2, 3, 0])
        tags = '<tag k="leisure" v="park"/>' if index != 1 else ""
        if index == 3:
            tags += '<tag k="access" v="private"/>'
        ways.append(f'<way id="{100 + index}">{ring}{tags}</way>')
    file.write_text(
        '<osm version="0.6" generator="geomind-test">'
        + "".join(nodes + ways)
        + """
        <way id="104"><nd ref="2"/><nd ref="3"/><tag k="leisure" v="park"/></way>
        <way id="105"><nd ref="1"/><nd ref="20"/><nd ref="4"/><nd ref="1"/>
          <tag k="leisure" v="park"/></way>
        <relation id="200">
          <member type="way" ref="100" role="outer"/>
          <member type="way" ref="101" role="inner"/>
          <tag k="type" v="multipolygon"/><tag k="leisure" v="park"/>
          <tag k="name" v="Lake park"/>
        </relation>
        <relation id="201">
          <member type="relation" ref="200" role="outer"/>
          <tag k="type" v="multipolygon"/><tag k="leisure" v="park"/>
        </relation>
        <relation id="202">
          <member type="way" ref="104" role="outer"/>
          <tag k="type" v="multipolygon"/><tag k="leisure" v="park"/>
        </relation>
        </osm>""",
        encoding="utf8",
    )


def manifest(folder: Path) -> None:
    meta = {"files": {p.name: checksum(p) for p in folder.iterdir()}}
    write_json(folder / "manifest.json", {**meta, "id": fingerprint(meta)})


def inputs(home: Path) -> tuple[gpd.GeoDataFrame, Path]:
    land = gpd.GeoDataFrame(
        {"geoid": ["00000000001", "00000000002"], "population": [1000, 500]},
        geometry=[
            shapely.box(-73.99, 40.75, -73.98, 40.76),
            shapely.box(-73.95, 40.75, -73.94, 40.76),
        ],
        crs=4326,
    ).to_crs(parks.NY_METRIC)
    census = home / "gold/census"
    census.mkdir(parents=True)
    for file in ["land.parquet", "weights.parquet", "zones.parquet"]:
        land.to_parquet(census / file)
    manifest(census)
    sites = home / "streets/sites"
    sites.mkdir(parents=True)
    points = land.geometry.centroid
    np.savez_compressed(
        sites / "access.npz",
        population=[1000, 500],
        tract=[0, 1],
        park_m=[250, 2800],
        x=points.x.to_numpy(),
        y=points.y.to_numpy(),
    )
    write_json(sites / "candidates.json", [])
    (sites / "nearby.json.gz").write_bytes(gzip.compress(b"[]", mtime=0))
    manifest(sites)
    return land, sites / "access.npz"


@pytest.mark.optional
def test_park_delivery_keeps_lakes_and_avoids_duplicate_land(tmp_path, monkeypatch):
    pytest.importorskip("osmium")
    file = tmp_path / "fixture.osm"
    write_source(file)
    source = replace(
        parks.SOURCE,
        name=file.name,
        url="https://example.org/fixture.osm",
        provider="Fixture",
        license="Fixture",
        attribution="Test geometry",
    )
    monkeypatch.setattr(parks, "SOURCE", source)
    with httpx.Client() as client:
        record = acquire(tmp_path, source, lambda _: {"fixture": True}, client, local=file)
    street = tmp_path / "streets"
    with pytest.raises(ValueError, match="vintage"):
        parks.run(tmp_path, street)
    monkeypatch.setattr(parks, "SHA256", record["sha256"])
    land, access = inputs(tmp_path)
    output = parks.run(tmp_path, street)
    assert output["people"] == 1500
    support = output["support"]
    assert support["mapped_relation"] == support["mapped_way"] == 1
    assert support["ineligible_way"] == support["nested_skipped"] == 1
    assert support["incomplete_way"] == support["incomplete_relation"] == 1
    zero = output["results"]["0"]
    assert zero["area_weighted_people"] == pytest.approx(660, abs=1)
    assert zero["integration_people"] == 1000
    assert zero["anchor_people"] == 0
    assert output["results"]["1500"]["outside_people"] == pytest.approx(1000)
    assert output["results"]["300"]["anchor_people"] == 1000
    folder = street / "parks"
    assert output["id"] == verify_bundle(folder, parks.FILES)["id"]
    features = json.loads(gzip.decompress((folder / parks.FILES[0]).read_bytes()))["features"]
    assert [f["properties"]["id"] for f in features] == [200, 102]
    lake = shapely.Point(-73.988, 40.753)
    assert not shapely.geometry.shape(features[0]["geometry"]).covers(lake)
    with np.load(folder / parks.FILES[1], allow_pickle=False) as data:
        assert data["geoid"].tolist() == land.geoid.tolist()
        assert np.allclose(data["within_0"], [0.66, 0], atol=0.001)
        assert np.allclose(data["within_1500"], [1, 0])
    access.write_bytes(b"stale access")
    with pytest.raises(ValueError, match="Integrity"):
        parks.run(tmp_path, street)


def test_park_study_requires_matching_coordinate_system_and_weights(tmp_path):
    land, access = inputs(tmp_path)
    with pytest.raises(ValueError, match="planar"):
        parks.study(land, land.to_crs(4326), access)
    land.loc[0, "population"] += 1
    with pytest.raises(ValueError, match="disagree"):
        parks.study(land, land, access)
