"""Validated TLC geometries, projected areas and interior reference points."""

from pathlib import Path

import geopandas as gpd
import pandas as pd
import shapely
from shapely.geometry import MultiPolygon, Polygon

from geomind.config import Settings
from geomind.ingestion.registry import resolve
from geomind.ingestion.tlc import LOOKUP, ZONES, shape_member
from geomind.io import checksum, staged, write_json

NY_METRIC = 32618
WGS84 = 4326


def polygons_only(geom: shapely.Geometry) -> Polygon | MultiPolygon:
    if geom is None or geom.is_empty:
        raise ValueError("Missing geometry")
    fixed = shapely.make_valid(geom)
    if isinstance(fixed, (Polygon, MultiPolygon)):
        return fixed
    parts = [part for part in shapely.get_parts(fixed) if isinstance(part, (Polygon, MultiPolygon))]
    if not parts:
        raise ValueError("Expected polygonal geometry")
    return shapely.union_all(parts)


def prepare_zones(raw: gpd.GeoDataFrame, names: pd.DataFrame) -> gpd.GeoDataFrame:
    if raw.crs is None:
        raise ValueError("Unknown zone CRS")
    if raw.LocationID.isna().any() or names.LocationID.duplicated().any():
        raise ValueError("Invalid zone keys")
    z = raw[["LocationID", "geometry"]].copy().to_crs(NY_METRIC)
    z.geometry = z.geometry.map(polygons_only)
    z = z.dissolve("LocationID", as_index=False).merge(
        names, on="LocationID", how="left", validate="one_to_one"
    )
    z = z.rename(columns={"LocationID": "zone_id", "Zone": "name", "Borough": "borough"})
    if z[["name", "borough"]].isna().any().any() or not z.is_valid.all() or (z.area <= 0).any():
        raise ValueError("Invalid polygon or incomplete dimension join")
    z["area_km2"] = z.area / 1e6
    # A representative point is an anchor for labels and approximations only.
    p = z.representative_point()
    z["x_m"] = p.x
    z["y_m"] = p.y
    ll = p.to_crs(WGS84)
    z["lon"] = ll.x
    z["lat"] = ll.y
    if not (ll.x.between(-74.5, -73.5) & ll.y.between(40.3, 41.1)).all():
        raise ValueError("Outside expected NYC regional extent")
    return z.sort_values("zone_id").reset_index(drop=True)


def zone_path(home: Path) -> Path:
    return home / "silver" / "zones.parquet"


def build_zones(cfg: Settings) -> dict:
    archive = resolve(cfg.home, ZONES)
    lookup = resolve(cfg.home, LOOKUP)
    raw = gpd.read_file(f"/vsizip/{archive.resolve().as_posix()}/{shape_member(archive)}")
    names = pd.read_csv(lookup, keep_default_na=False)
    zones = prepare_zones(raw, names)
    if set(zones.zone_id) != set(range(1, 264)):
        raise ValueError("Incomplete geographic coverage, check boundary vintage")
    path = zone_path(cfg.home)
    with staged(path) as tmp:
        zones.to_parquet(tmp, index=False, compression="zstd")
    summary = {
        "zones": len(zones),
        "input_rows": len(raw),
        "invalid_repaired": int((~raw.is_valid).sum()),
        "source_crs": str(raw.crs),
        "crs": str(zones.crs),
        "sha256": checksum(path),
        "inputs": [checksum(archive), checksum(lookup)],
        "excluded_lookup_ids": [264, 265],
    }
    write_json(path.with_suffix(".json"), summary)
    return summary
