"""Projected geometry primitives for the New York region and coordinate-only H3."""

from collections.abc import Iterable
from math import asin, cos, radians, sin, sqrt
from time import perf_counter

import geopandas as gpd
import h3
import numpy as np
import pandas as pd
import shapely
from pyproj import Geod, Transformer
from scipy.spatial import cKDTree
from shapely.geometry import MultiPoint, Point, box

from geomind.geospatial.zones import NY_METRIC, WGS84

GEOD = Geod(ellps="WGS84")
LonLat = tuple[float, float]


def validate(point: LonLat) -> LonLat:
    lon, lat = point
    if not (-180 <= lon <= 180 and -90 <= lat <= 90):
        raise ValueError("Expected WGS84 longitude and latitude")
    return point


def transform(point: tuple[float, float], src: int, dst: int) -> tuple[float, float]:
    return Transformer.from_crs(src, dst, always_xy=True).transform(*point, errcheck=True)


def distance_m(a: LonLat, b: LonLat, *, spherical: bool = False) -> float:
    validate(a)
    validate(b)
    if not spherical:
        return float(GEOD.inv(*a, *b)[2])
    x, y, u, v = map(radians, (*a, *b))
    h = sin((v - y) / 2) ** 2 + cos(y) * cos(v) * sin((u - x) / 2) ** 2
    return 2 * 6371008.8 * asin(min(1, sqrt(h)))


def find_zones(zones: gpd.GeoDataFrame, points: Iterable[LonLat]) -> gpd.GeoDataFrame:
    frame = gpd.GeoDataFrame(geometry=[Point(validate(p)) for p in points], crs=WGS84).to_crs(
        zones.crs
    )
    # A boundary point can match more than one polygon. Do not arbitrarily pick one.
    return frame.sjoin(zones[["zone_id", "geometry"]], how="left", predicate="intersects")


def nearest(zones: gpd.GeoDataFrame, point: LonLat, k: int = 1) -> gpd.GeoDataFrame:
    if not 1 <= k <= len(zones):
        raise ValueError("Invalid number of nearest zones")
    z = zones.to_crs(NY_METRIC).copy()
    z["distance_m"] = z.distance(Point(transform(validate(point), WGS84, NY_METRIC)))
    return z.sort_values(["distance_m", "zone_id"]).head(k)


def catchment(zones: gpd.GeoDataFrame, sites: list[LonLat], radius_m: float) -> gpd.GeoDataFrame:
    if not 0 < radius_m <= 100000 or not sites:
        raise ValueError("Provide sites and positive local radius")
    shape = shapely.union_all(
        [Point(transform(validate(s), WGS84, NY_METRIC)).buffer(radius_m) for s in sites]
    )
    z = zones.to_crs(NY_METRIC)
    cropped = gpd.clip(z, shape, keep_geom_type=True).copy()
    cropped["area_share"] = cropped.area / z.area.loc[cropped.index]
    return cropped


def cells(
    zones: gpd.GeoDataFrame, sites: list[LonLat] | None = None, spacing_m: float = 1000
) -> gpd.GeoDataFrame:
    """Return clipped Voronoi cells for sites or a regular square grid."""
    z = zones.to_crs(NY_METRIC)
    mask = z.geometry.union_all()
    x, y, u, v = mask.bounds
    if sites:
        if len(set(sites)) != len(sites) or len(sites) < 2:
            raise ValueError("At least two distinct sites required")
        pts = MultiPoint([transform(validate(p), WGS84, NY_METRIC) for p in sites])
        shapes = list(shapely.voronoi_polygons(pts, extend_to=mask.envelope, ordered=True).geoms)
    else:
        if spacing_m <= 0 or (u - x) * (v - y) / spacing_m**2 > 100000:
            raise ValueError("Grid would be too dense")
        shapes = [
            box(i, j, i + spacing_m, j + spacing_m)
            for i in np.arange(x, u, spacing_m)
            for j in np.arange(y, v, spacing_m)
        ]
    result = gpd.GeoDataFrame({"cell_id": range(len(shapes))}, geometry=shapes, crs=NY_METRIC)
    result.geometry = result.intersection(mask)
    return result[result.area > 0]


def idw(
    xy: np.ndarray, values: np.ndarray, query: np.ndarray, k: int = 8, power: float = 2
) -> np.ndarray:
    """Inverse-distance interpolation in projected metres with exact-site handling."""
    if (
        k < 1
        or power <= 0
        or len(xy) != len(values)
        or not len(xy)
        or not np.isfinite(values).all()
    ):
        raise ValueError("Invalid interpolation inputs")
    dist, idx = cKDTree(xy).query(np.atleast_2d(query), k=list(range(1, min(k, len(xy)) + 1)))
    weights = np.maximum(dist, 1e-9) ** -power
    predicted = (weights * values[idx]).sum(axis=1) / weights.sum(axis=1)
    return np.where(dist[:, 0] == 0, values[idx[:, 0]], predicted)


def h3_compare(points: pd.DataFrame, resolutions: tuple[int, ...] = (7, 8, 9)) -> list[dict]:
    """Compare cell occupancy on observations with their own coordinates."""
    if (
        "zone_id" in points
        or "PULocationID" in points
        or not {"lat", "lon"} <= set(points)
        or points.empty
    ):
        raise ValueError("Coordinate observations only. Taxi zone records are excluded.")
    coords = [validate(p) for p in zip(points.lon, points.lat, strict=True)]
    result = []
    for res in resolutions:
        if not 0 <= res <= 15:
            raise ValueError("Invalid H3 resolution")
        start = perf_counter()
        index = [h3.latlng_to_cell(lat, lon, res) for lon, lat in coords]
        errors = [
            distance_m(p, tuple(reversed(h3.cell_to_latlng(c))))
            for p, c in zip(coords, index, strict=True)
        ]
        result.append(
            {
                "resolution": res,
                "cells": len(set(index)),
                "points": len(index),
                "mean_center_error_m": float(np.mean(errors)),
                "seconds": perf_counter() - start,
            }
        )
    return result
