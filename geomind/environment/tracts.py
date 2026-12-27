"""Common 20 and 30 metre grids, aligned to the satellite analysis and NYC land mask."""

from dataclasses import dataclass
from pathlib import Path

import geopandas as gpd
import numpy as np
from affine import Affine
from rasterio.features import rasterize

from geomind.geospatial.zones import NY_METRIC
from geomind.io import verify_bundle
from geomind.satellite.catalog import NORTH, SIDE, WEST


def land_layer(home: Path) -> tuple[gpd.GeoDataFrame, str]:
    root = home / "gold" / "census"
    meta = verify_bundle(root, ("land.parquet", "zones.parquet", "weights.parquet"))
    land = gpd.read_parquet(root / "land.parquet")
    if land.crs.to_epsg() != NY_METRIC or land.geoid.duplicated().any() or (land.area <= 0).any():
        raise ValueError("Expected unique Census tracts on a metric grid")
    return land, meta["id"]


@dataclass(frozen=True)
class Grid:
    transform: Affine
    labels: np.ndarray
    n: np.ndarray
    region: tuple[slice, slice]

    @property
    def size(self) -> int:
        return len(self.n)

    @property
    def inside(self) -> np.ndarray:
        return self.labels[self.region]

    def support(self, people: np.ndarray, areas: np.ndarray) -> dict:
        if people.shape != self.n.shape or areas.shape != self.n.shape:
            raise ValueError("Incompatible land support")
        projected = self.n * self.transform.a**2
        return {
            "tracts": int(self.size),
            "cells": int(self.n.sum()),
            "empty_tracts": int((self.n == 0).sum()),
            "empty_population": float(people[self.n == 0].sum()),
            "land_km2": float(projected.sum() / 1e6),
            "relative_area_error": float(projected.sum() / areas.sum() - 1),
            "p01_p50_p99_area_ratio": np.quantile(projected / areas, [0.01, 0.5, 0.99]).tolist(),
        }


def aligned(land: gpd.GeoDataFrame, resolution: int = 30) -> Grid:
    if land.crs.to_epsg() != NY_METRIC or resolution not in (20, 30) or not len(land):
        raise ValueError("Invalid projection, support or scale")
    a, b, c, d = land.total_bounds
    r = resolution
    cells = SIDE // r
    # Include the complete satellite footprint and an extra cell for gradient differences.
    j = int(min(np.floor((a - WEST) / r), 0)) - 2
    i = int(min(np.floor((NORTH - d) / r), 0)) - 2
    w = int(max(np.ceil((c - WEST) / r), cells)) - j + 2
    h = int(max(np.ceil((NORTH - b) / r), cells)) - i + 2
    if w * h > 16_000_000 or len(land) > 32000:
        raise ValueError("Outside supported city extent")
    t = Affine(r, 0, WEST + j * r, 0, -r, NORTH - i * r)
    codes = rasterize(
        ((g, k) for k, g in enumerate(land.geometry)),
        out_shape=(h, w),
        fill=-1,
        all_touched=False,
        transform=t,
        dtype="int16",
    )
    count = np.bincount(codes[codes >= 0], minlength=len(land))
    return Grid(t, codes, count, (slice(-i, cells - i), slice(-j, cells - j)))


def ratio(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    return np.divide(a, b, out=np.full(a.shape, np.nan), where=b > 0)


def aggregate(labels: np.ndarray, a: np.ndarray, n: int) -> tuple[np.ndarray, np.ndarray]:
    if labels.shape != a.shape or labels.max() >= n:
        raise ValueError("Inconsistent assignment geometry")
    keep = (labels >= 0) & np.isfinite(a)
    idx = labels[keep]
    count = np.bincount(idx, minlength=n)
    totals = np.bincount(idx, weights=a[keep], minlength=n)
    return count, ratio(totals, count)


def histogram(labels: np.ndarray, a: np.ndarray, n: int, thresholds: np.ndarray) -> np.ndarray:
    """Tract-specific bin counts. Equal values fall above their corresponding cut."""
    if (
        a.shape != labels.shape
        or labels.max() >= n
        or not len(thresholds)
        or (np.diff(thresholds) <= 0).any()
    ):
        raise ValueError("Need aligned values and strictly increasing cutoffs")
    valid = (labels >= 0) & np.isfinite(a)
    width = len(thresholds) + 1
    bins = labels[valid].astype("int32") * width + np.searchsorted(
        thresholds, a[valid], side="right"
    )
    return np.bincount(bins, minlength=width * n).reshape(n, width).astype("int32")


def exposure(
    counts: np.ndarray, total: np.ndarray, population: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    """Return modeled eligible residents and residents at or above each cutoff per tract."""
    if (
        counts.shape[0] != len(total)
        or total.shape != population.shape
        or counts.ndim != 2
        or (counts < 0).any()
    ):
        raise ValueError("Incompatible exposure arrays")
    observed = counts.sum(axis=1)
    if np.any(observed > total) or np.any(population < 0):
        raise ValueError("Invalid exposure denominators")
    scale = np.divide(population, total, out=np.zeros(len(total), float), where=total > 0)
    supported = observed * scale
    high = counts[:, 1:][:, ::-1].cumsum(1)[:, ::-1] * scale[:, None]
    return supported, high
