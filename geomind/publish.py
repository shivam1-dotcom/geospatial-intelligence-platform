"""Publish small, portable replay bundles. No serialized Python or trip-level records."""

from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

from geomind.config import Settings
from geomind.geospatial.explore import explore
from geomind.ingestion.cartography import feature, geojson_gzip
from geomind.io import checksum, read_json, staged, write_json
from geomind.lake.panel import Panel


def compact(matrix: np.ndarray) -> np.ndarray:
    if np.nanmax(matrix) > 32767 or np.nanmin(matrix) < 0:
        raise ValueError("Outside snapshot integer range")
    return np.where(np.isfinite(matrix), matrix, -1).astype("int16")


def publish_history(cfg: Settings, output: Path) -> dict:
    panel = Panel.read(cfg)
    meta = read_json(cfg.gold / "manifest.json")
    analysis_path = cfg.gold / "exploration.json"
    analysis = read_json(analysis_path) if analysis_path.is_file() else {}
    if analysis.get("dataset") != panel.dataset:
        analysis = explore(cfg)
    zone = panel.zones.copy()
    # Keep the original repaired polygons and unrounded anchor points for spatial predicates.
    with staged(output / "analysis.parquet") as tmp:
        zone[["zone_id", "lon", "lat", "geometry"]].to_crs(4326).to_parquet(
            tmp, index=False, compression="zstd"
        )
    zone.geometry = zone.geometry.simplify(14, preserve_topology=True)
    features = []
    stats = pd.read_parquet(cfg.gold / "trip_stats.parquet").set_index("zone_id")
    for i, r in enumerate(zone.to_crs(4326).itertuples()):
        props = analysis["zones"][i] | analysis["spatial"]["knn"]["local"][i]
        props.update(
            {
                "area_km2": round(r.area_km2, 5),
                "lon": round(r.lon, 6),
                "lat": round(r.lat, 6),
                "service_zone": r.service_zone,
                "key": i,
            }
        )
        if r.zone_id in stats.index:
            row = stats.loc[r.zone_id]
            props["distance_deciles"] = row.distance_deciles.tolist()
            props["fare_deciles"] = row.fare_deciles.tolist()
            props["mean_duration_min"] = row.mean_duration_min
        features.append(feature(r.geometry, props))
    geojson_gzip(features, output / "zones.geojson.gz")
    with staged(output / "history.npz") as tmp:
        np.savez_compressed(tmp, pickups=compact(panel.counts), arrivals=compact(panel.arrivals))
    flows = pd.read_parquet(cfg.gold / "flows.parquet")
    training = pd.read_parquet(cfg.gold / "train_flows.parquet")
    # Include bounded flow detail per origin, and distinguish training-only flows.
    for frame, name in ((flows, "flows"), (training, "train_flows")):
        view = (
            frame.sort_values(["origin", "trips", "destination"], ascending=[True, False, True])
            .groupby("origin")
            .head(16)
        )
        write_json(
            output / f"{name}.json", view.round(3).replace({np.nan: None}).to_dict(orient="records")
        )
    result = {
        "dataset": panel.dataset,
        "profile": cfg.profile,
        "city": "New York City",
        "source": "NYC TLC · Yellow Taxi",
        "source_url": "https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page",
        "version": 1,
        "kind": "Historical replay",
        "period": meta["study"],
        "start_utc": panel.times[0].tz_convert("UTC").isoformat(),
        "timezone": "America/New_York",
        "bins": len(panel.times),
        "minutes": 15,
        "zone_ids": list(map(int, panel.zones.zone_id)),
        "total": meta["pickups"],
        "missing_cells": meta["missing_cells"],
        "test_start": panel.offset(cfg.study.test),
        "default_index": panel.offset(cfg.study.test) + 18 * 4,
        "profiles": {k: analysis[k] for k in ("hour", "weekday", "weekend", "holiday", "day")},
        "spatial": {
            k: {a: b for a, b in v.items() if a != "local"} for k, v in analysis["spatial"].items()
        },
        "sources": [
            {
                "month": r["month"],
                "input": r["input"],
                "raw": r["raw"],
                "accepted": r["accepted"],
                "rejected": r["rejected"],
            }
            for r in meta["partitions"]
        ],
        "created": datetime.now(UTC).isoformat(),
        "files": {
            f: checksum(output / f)
            for f in (
                "history.npz",
                "analysis.parquet",
                "zones.geojson.gz",
                "flows.json",
                "train_flows.json",
                "base.geojson.gz",
                "cartography.json",
            )
            if (output / f).is_file()
        },
    }
    write_json(output / "snapshot.json", result)
    return result
