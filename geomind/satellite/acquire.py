"""Ingest pinned STAC documents and native, lossless windows from public COGs."""

import hashlib
import logging
import math
import tempfile
import time
from dataclasses import asdict
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import numpy as np
import rasterio as rio
from rasterio.windows import Window, from_bounds

from geomind.config import Settings
from geomind.ingestion.registry import acquire, receipt, resolve
from geomind.io import read_json, write_json
from geomind.satellite.catalog import BBOX, EPSG, OPTICAL, SAS, SCENES, Scene, validate


class PrivateURLs(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        # The STAC documents are public. Never log a temporary asset URL.
        if "sig=" in record.getMessage().lower():
            record.msg = "Planetary Computer raster request failed. Temporary URL omitted."
            record.args = ()
        return True


def signed(client: httpx.Client, url: str) -> str:
    response = client.get(SAS, params={"href": url})
    response.raise_for_status()
    access = response.json()["href"]
    if access.partition("?")[0] != url or not urlsplit(access).query:
        raise ValueError("Incorrect asset in temporary authorization")
    return access


def native_window(src: rio.DatasetReader) -> Window:
    region = from_bounds(*BBOX, src.transform)
    x, y = math.floor(region.col_off + 1e-7), math.floor(region.row_off + 1e-7)
    end_x = math.ceil(region.col_off + region.width - 1e-7)
    end_y = math.ceil(region.row_off + region.height - 1e-7)
    if x < 0 or y < 0 or end_x > src.width or end_y > src.height:
        raise ValueError("Study footprint outside raster")
    return Window(x, y, end_x - x, end_y - y)


def digest(a: np.ndarray) -> str:
    return hashlib.sha256(np.ascontiguousarray(a).tobytes()).hexdigest()


def extract(src: rio.DatasetReader, scene: Scene, key: str, path: Path) -> dict:
    band = scene.bands[key]
    if (
        src.count != 1
        or src.crs is None
        or src.crs.to_epsg() != EPSG
        or src.dtypes[0] != band.dtype
        or not np.allclose(
            [src.transform.a, src.transform.e, src.transform.b, src.transform.d],
            [band.resolution, -band.resolution, 0, 0],
            rtol=0,
            atol=1e-7,
        )
    ):
        raise ValueError("Unexpected raster dimensions, type or projection")
    w = native_window(src)
    affine = src.window_transform(w)
    values = src.read(1, window=w, masked=False)
    if values.shape != (int(w.height), int(w.width)):
        raise ValueError("Partial native read")
    if band.nodata is not None and np.all(values == band.nodata):
        raise ValueError("Raster window is all fill")
    # Retain source integers, original grid and actual TIFF nodata.
    # Some USGS QA files store fill only in the catalog or a bit flag.
    with rio.open(
        path,
        "w",
        driver="GTiff",
        width=values.shape[1],
        height=values.shape[0],
        count=1,
        dtype=band.dtype,
        crs=src.crs,
        transform=affine,
        nodata=src.nodata,
        tiled=True,
        blockxsize=256,
        blockysize=256,
        compress="deflate",
        predictor=2,
    ) as dst:
        dst.write(values, 1)
        dst.set_band_description(1, key)
        dst.update_tags(scene=scene.item, date=scene.date, band=key)
    return {
        "scene": scene.item,
        "band": key,
        "epsg": EPSG,
        "source_shape": list(src.shape),
        "source_affine": list(src.transform)[:6],
        "window": [w.col_off, w.row_off, w.width, w.height],
        "affine": list(affine)[:6],
        "shape": list(values.shape),
        "min": int(values.min()),
        "max": int(values.max()),
        "native_sha256": digest(values),
        "native_nodata": src.nodata,
        "encoding": "Native cells in a lossless GeoTIFF window. No scaling, interpolation or filtering.",
        "spec": asdict(band),
    }


def verify(path: Path, fields: dict) -> dict:
    with rio.open(path) as ds:
        if (
            ds.crs.to_epsg() != EPSG
            or ds.count != 1
            or list(ds.shape) != fields["shape"]
            or list(ds.transform)[:6] != fields["affine"]
            or digest(ds.read(1)) != fields["native_sha256"]
        ):
            raise ValueError("Raster window changed during publication")
    return fields


def fetch(
    home: Path, scene: Scene, key: str, t: dict, client: httpx.Client, refresh: bool = False
) -> dict:
    source = scene.asset(t, key)
    record = receipt(home, source)
    if record.is_file() and not refresh:
        resolve(home, source)
        return read_json(record)
    started = time.perf_counter()
    with tempfile.TemporaryDirectory(dir=home / "tmp") as temp:
        target = Path(temp) / source.name
        for attempt in range(3):
            try:
                address = source.url if scene.group == OPTICAL else signed(client, source.url)
                with rio.Env(
                    GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR",
                    GDAL_HTTP_TIMEOUT="120",
                    GDAL_HTTP_CONNECTTIMEOUT="25",
                    GDAL_HTTP_MAX_RETRY="2",
                    GDAL_HTTP_RETRY_DELAY="2",
                    GDAL_CACHEMAX=32 * 1024 * 1024,
                    CPL_VSIL_CURL_CACHE_SIZE=8388608,
                    CPL_VSIL_CURL_ALLOWED_EXTENSIONS=".tif,.TIF",
                ):
                    with rio.open(address) as ds:
                        fields = extract(ds, scene, key, target)
                break
            except (httpx.HTTPError, rio.errors.RasterioError, OSError):
                if attempt == 2:
                    raise OSError(
                        f"Could not read remote pixels for {scene.item} {key}. Re-run to resume."
                    ) from None
                time.sleep(2**attempt)
        fields.update(
            {
                "item_url": scene.source().url,
                "source_multihash": t["assets"][key].get("file:checksum"),
                "source_bytes": t["assets"][key].get("file:size"),
                "read_seconds": round(time.perf_counter() - started, 3),
            }
        )
        return acquire(
            home, source, lambda p: verify(p, fields), client, local=target, refresh=refresh
        )


def run(cfg: Settings, refresh: bool = False, metadata_only: bool = False) -> dict:
    cfg.init()
    home = cfg.home
    (home / "tmp").mkdir(exist_ok=True)
    flt = PrivateURLs()
    loggers = [
        logging.getLogger(s)
        for s in ("rasterio._env", "rasterio._base", "rasterio._err", "rasterio.env", "rasterio")
    ]
    for logger in loggers:
        logger.addFilter(flt)
    try:
        with httpx.Client(
            timeout=80,
            follow_redirects=True,
            headers={"User-Agent": "GeoMindAI/0.1 satellite research"},
        ) as client:
            items = []
            assets = []
            for scene in SCENES:

                def check(p: Path, selected: Scene = scene) -> dict:
                    return validate(read_json(p), selected)

                item = acquire(home, scene.source(), check, client, refresh=refresh)
                validate(read_json(resolve(home, scene.source())), scene)
                items.append(item)
                print("verified", scene.item, flush=True)
            if not metadata_only:
                for scene in SCENES:
                    stac = read_json(resolve(home, scene.source()))
                    for key in scene.bands:
                        meta = fetch(home, scene, key, stac, client, refresh)
                        print(scene.item, key, meta["schema"]["shape"], meta["bytes"], flush=True)
                        assets.append(meta)
        return {"epsg": EPSG, "extent": BBOX, "items": items, "windows": assets}
    finally:
        for logger in loggers:
            logger.removeFilter(flt)


def path_for(home: Path, scene: Scene, key: str) -> Path:
    t = read_json(resolve(home, scene.source()))
    validate(t, scene)
    return resolve(home, scene.asset(t, key))


def download(
    cfg: Settings, refresh: bool = False, metadata_only: bool = False, output: Path | None = None
) -> dict:
    report = run(cfg, refresh, metadata_only)
    if output is not None:
        write_json(output, report)
    return {
        "items": len(report["items"]),
        "windows": len(report["windows"]),
        "bytes": sum(a["bytes"] for a in report["windows"]),
        "extent": report["extent"],
        "epsg": EPSG,
    }
