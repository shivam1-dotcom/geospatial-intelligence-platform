"""Build a typed, row-stochastic zone graph strictly inside the fit period.

For a signal X of shape (zones, features), A @ X gathers values from columns
into the zone on each row. Outbound and inbound normalizations are independent.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd

from geomind.config import NY, Settings
from geomind.geospatial.statistics import weights
from geomind.geospatial.zones import zone_path
from geomind.io import checksum, fingerprint, read_json, staged, write_json
from geomind.lake.session import database, sql_path
from geomind.lake.silver import silver_path


def normalize(values: np.ndarray, top_k: int = 8) -> np.ndarray:
    """Retain strong edges deterministically. Leave islands empty for residual paths."""
    if values.ndim != 2 or values.shape[0] != values.shape[1] or top_k < 1:
        raise ValueError("Expected a square graph and positive neighbour count")
    if not np.isfinite(values).all() or (values < 0).any():
        raise ValueError("Invalid edge strength")
    edges = values.astype("float32", copy=True)
    np.fill_diagonal(edges, 0)
    weaker = np.argsort(-edges, axis=1, kind="stable")[:, top_k:]
    np.put_along_axis(edges, weaker, 0, axis=1)
    total = edges.sum(axis=1, keepdims=True)
    return np.divide(edges, total, where=total > 0, out=np.zeros_like(edges))


def regime(times: pd.DatetimeIndex) -> np.ndarray:
    """The matching SQL uses weekday/weekend and 6-hour New York wall-clock bands."""
    if times.tz is None:
        raise ValueError("Supply timezone-aware issue times")
    local = times.tz_convert(NY)
    return np.asarray((local.dayofweek >= 5) * 4 + local.hour // 6, dtype=np.int64)


@dataclass(frozen=True)
class Relations:
    ids: np.ndarray
    queen: np.ndarray
    distance: np.ndarray
    outbound: np.ndarray
    inbound: np.ndarray
    periodic: np.ndarray

    def validate(self) -> None:
        n = len(self.ids)
        if len(set(self.ids.tolist())) != n or self.periodic.shape != (8, n, n):
            raise ValueError("Invalid node keys or temporal graph shape")
        for a in (self.queen, self.distance, self.outbound, self.inbound, *self.periodic):
            if a.shape != (n, n) or not np.isfinite(a).all() or (a < 0).any() or a.diagonal().any():
                raise ValueError("Invalid adjacency matrix")
            s = a.sum(axis=1)
            if not np.allclose(s, (s > 0).astype(float), atol=1e-6):
                raise ValueError("Graph rows must sum to zero or one")

    def describe(self) -> dict:
        self.validate()
        return {
            name: {
                "edges": int(np.count_nonzero(a)),
                "island_rows": int((a.sum(axis=-1) == 0).sum()),
            }
            for name, a in vars(self).items()
            if name != "ids"
        }


def assemble(zones: gpd.GeoDataFrame, flow: pd.DataFrame, top_k: int = 8) -> Relations:
    ids = zones.zone_id.to_numpy(dtype=np.int64)
    n = len(ids)
    keys = {int(i): j for j, i in enumerate(ids)}
    raw = np.zeros((8, n, n), dtype=np.float64)
    for r in flow.itertuples(index=False):
        if r.origin not in keys or r.destination not in keys:
            continue
        if not 0 <= r.band < 8 or r.trips < 0 or not np.isfinite(r.trips):
            raise ValueError("Bad flow observation")
        raw[int(r.band), keys[r.origin], keys[r.destination]] += r.trips
    whole = raw.sum(axis=0)
    result = Relations(
        ids,
        weights(zones, "queen").astype("f"),
        normalize(weights(zones, "distance", radius_m=6000), top_k),
        normalize(whole, top_k),
        normalize(whole.T, top_k),
        np.stack([normalize(a.T, top_k) for a in raw]),
    )
    result.validate()
    return result


def folder(cfg: Settings) -> Path:
    return cfg.home / "graphs" / cfg.profile


def cutoff(cfg: Settings) -> datetime:
    """Exclusive service completion cutoff in naive UTC matching silver storage."""
    return (
        datetime.combine(cfg.study.validation, datetime.min.time(), tzinfo=NY).astimezone(UTC)
        - timedelta(minutes=15 * cfg.study.availability_lag_bins)
    ).replace(tzinfo=None)


def flow_records(cfg: Settings, paths: list[Path]) -> pd.DataFrame:
    if not paths:
        raise ValueError("No training partitions")
    files = ",".join(map(sql_path, paths))
    with database(cfg) as con:
        return con.execute(
            f"""
        WITH valid AS (
          SELECT origin,destination,dropoff_utc,
                 timezone('America/New_York',pickup_utc AT TIME ZONE 'UTC') AS ny
          FROM read_parquet([{files}],hive_partitioning=false)
          WHERE destination IS NOT NULL AND dropoff_utc < ? AND pickup_utc < dropoff_utc
            AND pickup_utc >= ? AND origin <> destination
        )
        SELECT origin,destination, (CASE WHEN isodow(ny)>5 THEN 4 ELSE 0 END
                + floor(hour(ny)/6))::INTEGER AS band,
                count(*) AS trips,max(dropoff_utc) AS last_dropoff
        FROM valid GROUP BY 1,2,3 ORDER BY 1,2,3
        """,
            [
                cutoff(cfg),
                datetime.combine(cfg.study.start, datetime.min.time(), tzinfo=NY)
                .astimezone(UTC)
                .replace(tzinfo=None),
            ],
        ).df()


def build(cfg: Settings, top_k: int = 8) -> dict:
    data = read_json(cfg.gold / "manifest.json")
    if (
        data["study"] != cfg.study.model_dump(mode="json")
        or checksum(zone_path(cfg.home)) != data["zone_file"]
    ):
        raise ValueError("Panel study or geometry is stale")
    zones = (
        gpd.read_parquet(zone_path(cfg.home))
        .set_index("zone_id")
        .loc[data["zone_ids"]]
        .reset_index()
    )
    # For non-monthly cutoffs the SQL still excludes all late completions.
    parts = [r for r in data["partitions"] if r["month"] + "-01" < str(cfg.study.validation)]
    paths = [silver_path(cfg.home, r["month"]) for r in parts]
    if any(checksum(p) != r["sha256"] for p, r in zip(paths, parts, strict=True)):
        raise ValueError("Training partition checksum mismatch")
    flow = flow_records(cfg, paths)
    flow = flow[flow.origin.isin(data["zone_ids"]) & flow.destination.isin(data["zone_ids"])]
    if flow.empty or flow.last_dropoff.max() >= cutoff(cfg):
        raise ValueError("No eligible training flows or invalid cutoff")
    graph = assemble(zones, flow, top_k)
    dest = folder(cfg)
    with staged(dest / "relations.npz") as tmp:
        np.savez_compressed(tmp, **vars(graph))
    meta = {
        "dataset": data["dataset"],
        "version": 1,
        "nodes": len(graph.ids),
        "top_k": top_k,
        "cutoff_utc_exclusive": cutoff(cfg).isoformat() + "Z",
        "last_dropoff": flow.last_dropoff.max().isoformat() + "Z",
        "partitions": [r["month"] for r in parts],
        "cross_zone_trips": int(flow.trips.sum()),
        "sha256": checksum(dest / "relations.npz"),
        "relations": graph.describe(),
        "periodicity": "Weekday and weekend, four six-hour local time bands. Inbound message direction.",
    }
    meta["id"] = fingerprint(meta)
    write_json(dest / "graph.json", meta)
    return meta


def read(cfg: Settings) -> tuple[Relations, dict]:
    dest = folder(cfg)
    path = dest / "relations.npz"
    meta = read_json(dest / "graph.json")
    study = read_json(cfg.gold / "manifest.json")
    if (
        meta["dataset"] != study["dataset"]
        or meta["sha256"] != checksum(path)
        or meta["cutoff_utc_exclusive"] != cutoff(cfg).isoformat() + "Z"
    ):
        raise ValueError("Mismatched graph. Run geomind spatial build-graph.")
    with np.load(path, allow_pickle=False) as data:
        g = Relations(**dict(data))
    if g.ids.tolist() != study["zone_ids"]:
        raise ValueError("Graph node order differs from the panel")
    g.validate()
    return g, meta
