"""Recount selected tract distributions from source images via point-in-polygon tests."""

from pathlib import Path

import geopandas as gpd
import numpy as np
import rasterio as rio
import shapely

from geomind.config import Settings
from geomind.io import checksum, write_json


def audit(home: Path, n: int = 128, seed: int = 42) -> dict:
    land = gpd.read_parquet(home / "gold" / "census" / "land.parquet")
    archive = home / "gold" / "environment" / "heat.npz"
    with np.load(archive, allow_pickle=False) as data:
        known = dict(data)
    eligible = np.flatnonzero(known["hist_2023_5"].sum(axis=1) > 0)
    selection = np.random.default_rng(seed).choice(eligible, n, replace=False)
    maximum = 0.0
    compared = 0
    observed = 0
    for yr in [2018, 2023, 2024]:
        with rio.open(home / "silver" / "satellite" / f"thermal-{yr}.tif") as image:
            dn, qa, water = image.read()
            x = image.bounds.left + 30 * (np.arange(image.width) + 0.5)
            y = image.bounds.top - 30 * (np.arange(image.height) + 0.5)
        for index in selection:
            geom = land.geometry.iloc[index]
            a, b, c, d = geom.bounds
            u = (x >= a) & (x <= c)
            v = (y >= b) & (y <= d)
            inside = shapely.contains_xy(geom, x[u][None, :], y[v][:, None])
            rows, cols = np.nonzero(inside)
            i, j = np.flatnonzero(v)[rows], np.flatnonzero(u)[cols]
            for cap in [3, 4, 5]:
                valid = (
                    (qa[i, j] >= 0)
                    & (qa[i, j] <= 100 * cap)
                    & (water[i, j] == 0)
                    & (dn[i, j] != -32768)
                )
                t = dn[i, j][valid] / 100.0
                key = f"{yr}_{cap}"
                bins = np.histogram(t, bins=np.r_[-np.inf, known["temperature_cutoffs"], np.inf])[0]
                if not np.array_equal(bins, known[f"hist_{key}"][index]):
                    raise ValueError(f"Histogram mismatch in {key}")
                compared += 1
                original = known[f"thermal_{key}"][index]
                if len(t):
                    if not np.isfinite(original):
                        raise ValueError("Missing thermal mean")
                    observed += 1
                    maximum = max(maximum, abs(float(t.mean() - original)))
                elif not np.isnan(original):
                    raise ValueError("Empty thermal distribution should have no mean")
    if observed == 0 or maximum > 0.00001:
        raise ValueError("Independent mean check failed")
    return {
        "seed": seed,
        "n_tracts": n,
        "sampling": "Positive support in 2023 at 5 K",
        "histograms_matched": compared,
        "nonempty": observed,
        "maximum_mean_error_c": maximum,
        "sha256": checksum(archive),
    }


if __name__ == "__main__":
    result = audit(Settings().home)
    print(result)
    write_json(Path("reports/heat-check.json"), result)
