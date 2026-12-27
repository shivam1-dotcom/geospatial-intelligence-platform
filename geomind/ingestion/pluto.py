"""NYC Planning December 2023 PLUTO commercial context. Never extract owner attributes."""

import csv
import io
import zipfile
from pathlib import Path

import httpx
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
from pyproj import Transformer
from scipy.spatial import cKDTree

from geomind.config import Settings
from geomind.ingestion.open_nyc import TERMS
from geomind.ingestion.registry import Source, acquire, resolve
from geomind.io import checksum, read_json, staged, write_json

COLUMNS = (
    "borough",
    "landuse",
    "strgearea",
    "factryarea",
    "retailarea",
    "comarea",
    "version",
    "latitude",
    "longitude",
)
AREAS = ("strgearea", "factryarea", "retailarea", "comarea")
CSV = "pluto_23v3_1.csv"
ZIP_SHA = "df285a7f7b3945a12fe17d18bbc4efa33e40f59bf2456e3312c04be1d5619574"
SOURCE = Source(
    "nyc_pluto_23v3_1_arc_csv.zip",
    "https://s-media.nyc.gov/agencies/dcp/assets/files/zip/data-tools/bytes/pluto/nyc_pluto_23v3_1_arc_csv.zip",
    "New York City Department of City Planning",
    TERMS,
    "NYC Department of City Planning, PLUTO 23v3.1, December 2023",
    "December 2023",
    "tax lot, approximate WGS84 point",
    "historical snapshot",
    "quarterly series",
    "pluto-23v3.1",
)
N = 858598


def inspect(path: Path) -> dict:
    if checksum(path) != ZIP_SHA:
        raise ValueError("Use the reviewed PLUTO 23v3.1 archive")
    with zipfile.ZipFile(path) as z:
        with z.open(CSV) as stream:
            fields = next(csv.reader(io.TextIOWrapper(stream, encoding="utf-8-sig", newline="")))
        if not set(COLUMNS) <= set(fields) or "PLUTODD23v3_1.pdf" not in z.namelist():
            raise ValueError("Unrecognized PLUTO schema")
        return {
            "member": CSV,
            "bytes_original": z.getinfo(CSV).file_size,
            "columns": len(fields),
            "retained_fields": list(COLUMNS),
            "dictionary": "PLUTODD23v3_1.pdf",
            "crs": "EPSG:4326",
        }


def clean(frame: pd.DataFrame) -> pd.DataFrame:
    if (
        not frame.version.eq("23v3.1").fillna(False).all()
        or not frame.borough.isin(["BX", "MN", "QN", "BK", "SI"]).all()
    ):
        raise ValueError("Mixed land-use versions or invalid borough")
    valid = frame.longitude.between(-74.30, -73.65) & frame.latitude.between(40.46, 40.96)
    result = frame.loc[valid, [*COLUMNS]].copy()
    if (result[list(AREAS)] < 0).any().any() or np.isinf(
        result[list(AREAS)].to_numpy(dtype=float)
    ).any():
        raise ValueError("Invalid floor area")
    if not result.landuse.dropna().isin([f"{i:02}" for i in range(1, 12)]).all():
        raise ValueError("Unexpected DCP land-use category")
    return result


def download(cfg: Settings, local: Path | None = None, refresh: bool = False) -> dict:
    cfg.init()
    with httpx.Client(
        follow_redirects=True,
        timeout=180,
        headers={"User-Agent": "GeoMindAI/0.1 historical land-use research"},
    ) as client:
        report = acquire(cfg.home, SOURCE, inspect, client, local=local, refresh=refresh)
    directory = cfg.home / "silver" / "pluto"
    file = directory / "context.parquet"
    with (
        zipfile.ZipFile(resolve(cfg.home, SOURCE)) as z,
        z.open(CSV) as stream,
        staged(file) as tmp,
    ):
        writer = None
        total = valid = industrial = storage = missing = 0
        try:
            dtype = {
                field: ("float64" if field in (*AREAS, "latitude", "longitude") else "string")
                for field in COLUMNS
            }
            for frame in pd.read_csv(
                stream, dtype=dtype, usecols=COLUMNS, chunksize=40000, encoding="utf-8-sig"
            ):
                total += len(frame)
                sample = clean(frame)
                valid += len(sample)
                eligible = sample.landuse.eq("06").fillna(False)
                industrial += int(eligible.sum())
                storage += int((eligible & (sample.strgearea > 0)).sum())
                missing += int(sample.landuse.isna().sum())
                table = pa.Table.from_pandas(sample, preserve_index=False)
                if writer is None:
                    writer = pq.ParquetWriter(tmp, table.schema, compression="zstd")
                writer.write_table(table)
        finally:
            if writer is not None:
                writer.close()
        if total != N or storage == 0:
            raise ValueError("Missing lots or incompatible PLUTO vintage")
    report["summary"] = {
        "rows": total,
        "valid_points": valid,
        "bad_location": total - valid,
        "land_use_missing": missing,
        "industrial": industrial,
        "industrial_with_storage": storage,
        "derived_sha256": checksum(file),
    }
    write_json(directory / "manifest.json", report)
    return report


def context(home: Path, xy: np.ndarray, radius: int) -> tuple[list[dict], dict]:
    root = home / "silver" / "pluto"
    meta = read_json(root / "manifest.json")
    file = root / "context.parquet"
    if meta["sha256"] != ZIP_SHA or meta["summary"]["derived_sha256"] != checksum(file):
        raise ValueError("Land use archive changed")
    tr = Transformer.from_crs(4326, 32618, always_xy=True)
    trees = cKDTree(xy)
    # Count only positive reported floor area. Zero and missing values may be unavailable.
    result = [
        {
            "lots": 0,
            "industrial_lots": 0,
            "storage_lots": 0,
            "storage_sqft": 0,
            "factory_sqft": 0,
            "commercial_sqft": 0,
            "retail_sqft": 0,
        }
        for _ in xy
    ]
    for batch in pq.ParquetFile(file).iter_batches(40000):
        df = batch.to_pandas()
        points = np.column_stack(tr.transform(df.longitude, df.latitude))
        groups = cKDTree(points).query_ball_point(trees.data, radius)
        for site, indices in zip(result, groups, strict=True):
            if not indices:
                continue
            nearby = df.iloc[indices]
            industry = nearby[nearby.landuse == "06"]
            site["lots"] += len(nearby)
            site["industrial_lots"] += len(industry)
            site["storage_lots"] += int((industry.strgearea > 0).sum())
            site["storage_sqft"] += int(industry.strgearea.sum())
            site["factory_sqft"] += int(industry.factryarea.sum())
            site["commercial_sqft"] += int(nearby.comarea.sum())
            site["retail_sqft"] += int(nearby.retailarea.sum())
    return result, {
        "source": ZIP_SHA,
        "attribution": SOURCE.attribution,
        "url": SOURCE.url,
        "terms": SOURCE.license,
        "rule": "Warehouse screening requires a nearby industrial lot (06) with positive storage or loft floor area.",
        "eligible": sum(r["storage_lots"] > 0 for r in result),
    }
