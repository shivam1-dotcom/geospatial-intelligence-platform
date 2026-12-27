"""Census cartography for the offline base map. Never routable or a traffic sensor."""

import gzip
import json
from dataclasses import replace
from pathlib import Path

import geopandas as gpd
import httpx
import pyogrio
import shapely
from shapely.geometry import box

from geomind.config import Settings
from geomind.geospatial.zones import NY_METRIC
from geomind.ingestion.registry import Source, acquire, resolve
from geomind.io import staged, write_json

CENSUS = "https://www2.census.gov/geo/tiger"
COUNTIES = (
    "36005",
    "36047",
    "36061",
    "36081",
    "36085",
    "34017",
    "34003",
    "34039",
    "36059",
    "36119",
    "34013",
)
EXTENT = box(-74.37, 40.45, -73.61, 40.97)


def cartography_source(code: str | None = None) -> Source:
    name = f"tl_2024_{code}_roads.zip" if code else "cb_2024_us_county_500k.zip"
    url = f"{CENSUS}/TIGER2024/ROADS/{name}" if code else f"{CENSUS}/GENZ2024/shp/{name}"
    return Source(
        name,
        url,
        "US Census Bureau",
        "US government public data",
        "US Census Bureau TIGER/Line and Cartographic Boundaries, 2024",
        "2024",
        "street line" if code else "county 1:500,000",
        "vintage",
        "annual",
        "tiger-2024-v1",
    )


def inspect_cartography(path: Path) -> dict:
    info = pyogrio.read_info(path)
    required = (
        {"MTFCC", "FULLNAME", "LINEARID"}
        if "roads" in path.name
        else {"GEOID", "STATEFP", "COUNTYFP"}
    )
    if "areawater" in path.name:
        required = {"HYDROID", "AWATER", "MTFCC"}
    if info["crs"] != "EPSG:4269" or not required <= set(info["fields"]):
        raise ValueError("Unexpected Census schema")
    return {"fields": list(info["fields"]), "rows": info["features"], "crs": info["crs"]}


def feature(geometry: shapely.Geometry, properties: dict) -> dict:
    shape = shapely.set_precision(geometry, 0.00001)
    return {
        "type": "Feature",
        "geometry": json.loads(shapely.to_geojson(shape)),
        "properties": properties,
    }


def geojson_gzip(features: list[dict], path: Path) -> None:
    data = json.dumps(
        {"type": "FeatureCollection", "features": features},
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
    ).encode()
    with staged(path) as temp:
        temp.write_bytes(gzip.compress(data, compresslevel=6, mtime=0))


def build_map(cfg: Settings, output: Path) -> dict:
    cfg.init()
    receipts = []
    features = []
    with httpx.Client(timeout=90, follow_redirects=True) as client:
        for code in (None, *COUNTIES):
            src = cartography_source(code)
            receipts.append(acquire(cfg.home, src, inspect_cartography, client))
            data = gpd.read_file(resolve(cfg.home, src), bbox=EXTENT.bounds).to_crs(4326)
            if not code:
                land = data.geometry.make_valid().intersection(EXTENT).union_all().simplify(0.00008)
                continue
            water_name = f"tl_2024_{code}_areawater.zip"
            water_src = replace(
                src,
                name=water_name,
                url=f"{CENSUS}/TIGER2024/AREAWATER/{water_name}",
                spatial_resolution="water polygon",
            )
            receipts.append(acquire(cfg.home, water_src, inspect_cartography, client))
            water = gpd.read_file(resolve(cfg.home, water_src), bbox=EXTENT.bounds).to_crs(4326)
            water = water[water.AWATER >= 100000]
            if len(water):
                land = land.difference(water.geometry.make_valid().union_all())
            data = data[data.MTFCC.isin(["S1100", "S1200", "S1400", "S1630"])]
            data = gpd.clip(data, EXTENT, keep_geom_type=True).to_crs(NY_METRIC)
            for category, group in data.groupby("MTFCC"):
                if category == "S1400" and code not in (
                    "36061",
                    "36047",
                    "36081",
                    "36005",
                    "34017",
                ):
                    continue
                roads = group.geometry
                if category == "S1400":
                    roads = roads[roads.length > 125]
                lines = roads.simplify(12).to_crs(4326)
                if len(lines):
                    features.append(
                        feature(
                            shapely.multilinestrings(shapely.get_parts(lines.values)),
                            {"kind": category},
                        )
                    )
    features.insert(0, feature(land.simplify(0.00006), {"kind": "land"}))
    geojson_gzip(features, output / "base.geojson.gz")
    write_json(output / "cartography.json", receipts)
    return {"features": len(features), "size": (output / "base.geojson.gz").stat().st_size}
