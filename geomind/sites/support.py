"""Area-weighted Census support and deterministic street-junction sampling."""

from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely
from pyproj import Transformer
from scipy.spatial import cKDTree
from sklearn.cluster import KMeans
from threadpoolctl import threadpool_limits

from geomind.geospatial.population import BOROUGHS
from geomind.geospatial.zones import NY_METRIC
from geomind.io import checksum, read_json
from geomind.transport.network import Network

GRID = 400
PER_BOROUGH = 8
MAX_OFFSET = 500.0
PROJECT = Transformer.from_crs(4326, NY_METRIC, always_xy=True)
UNPROJECT = Transformer.from_crs(NY_METRIC, 4326, always_xy=True)


def project(coords: np.ndarray) -> np.ndarray:
    return np.column_stack(PROJECT.transform(coords[:, 0], coords[:, 1]))


def disaggregate(land: gpd.GeoDataFrame, meters: int = GRID) -> pd.DataFrame:
    """One numerical integration point per populated tract × grid fragment."""
    if land.crs is None or land.crs.to_epsg() != NY_METRIC or not 100 <= meters <= 2000:
        raise ValueError("Use a metric land layer and a grid of 100–2000 m")
    x0, y0, x1, y1 = land.total_bounds / meters
    x, y = (
        np.mgrid[int(np.floor(x0)) : int(np.ceil(x1)), int(np.floor(y0)) : int(np.ceil(y1))]
        * meters
    )
    boxes = shapely.box(x.ravel(), y.ravel(), x.ravel() + meters, y.ravel() + meters)
    shapes = land.geometry.array
    i, j = shapely.STRtree(boxes).query(shapes, predicate="intersects")
    order = np.lexsort((j, i))
    i = i[order]
    j = j[order]
    parts = shapely.intersection(shapes[i], boxes[j], grid_size=0.01)
    area = shapely.area(parts)
    population = land.population.to_numpy(dtype=float)
    keep = (area > 0) & (population[i] > 0)
    i, area, parts = i[keep], area[keep], parts[keep]
    fraction = area / np.bincount(i, weights=area, minlength=len(land))[i]
    point = shapely.point_on_surface(parts)
    out = pd.DataFrame(
        {
            "tract": i.astype("i4"),
            "cell": j[keep].astype("i4"),
            "x": shapely.get_x(point),
            "y": shapely.get_y(point),
            "area_m2": area,
            "share": fraction,
            "population": population[i] * fraction,
        }
    )
    if not np.allclose(
        np.bincount(i, weights=out.population, minlength=len(land)), population, atol=1.0e-6
    ):
        raise ValueError("Grid conversion did not conserve each tract")
    if not np.isfinite(out.to_numpy()).all():
        raise ValueError("Invalid representative coordinates")
    return out


def pickup_context(bundle: Path, zones: gpd.GeoDataFrame) -> tuple[np.ndarray, dict]:
    """Pickup totals per native zone per day per square km, never a point-level count."""
    meta = read_json(bundle / "snapshot.json")
    ids = zones.zone_id.to_numpy()
    file = bundle / "history.npz"
    if (
        meta["profile"] != "full"
        or checksum(file) != meta["files"]["history.npz"]
        or not np.array_equal(ids, meta["zone_ids"])
    ):
        raise ValueError("Require aligned citywide NYC replay")
    with np.load(file, allow_pickle=False) as data:
        pickup = data["pickups"]
    days = (pd.Timestamp(meta["period"]["end"]) - pd.Timestamp(meta["period"]["start"])).days
    if (
        pickup.shape != (meta["bins"], len(ids))
        or int(pickup.sum()) != meta["total"]
        or np.min(pickup) < 0
        or days <= 0
    ):
        raise ValueError("Invalid or incomplete citywide series")
    return pickup.sum(axis=0) / days / zones.area_km2.to_numpy(), {
        "dataset": meta["dataset"],
        "days": days,
        "sha256": checksum(file),
    }


def intersections(net: Network) -> tuple[np.ndarray, dict[int, str]]:
    """Screen for named, non-motorway intersections with at least three physical neighbours."""
    street_mask = np.isin(
        net.category,
        [
            i
            for i, k in enumerate(net.kinds)
            if k
            in ("primary", "secondary", "tertiary", "residential", "unclassified", "living_street")
        ],
    )
    eligible = []
    labels = {}
    for node in net.core.tolist():
        incident = [*net.out(node), *net.incoming(node)]
        nearby = {
            int(net.v[e] if net.u[e] == node else net.u[e]) for e in incident if street_mask[e]
        }
        if len(nearby) < 3:
            continue
        names = sorted(
            {net.names[net.street[e]] for e in incident if street_mask[e] and net.street[e] > 0}
        )
        if len(names) >= 2:
            eligible.append(node)
            labels[node] = " & ".join(names[:2])
    return np.array(eligible, dtype="i4"), labels


def sample(
    net: Network,
    land: gpd.GeoDataFrame,
    units: pd.DataFrame,
    zones: gpd.GeoDataFrame,
    volume: np.ndarray,
    count: int = PER_BOROUGH,
) -> tuple[list[dict], np.ndarray, np.ndarray]:
    """Use population centres only to draw the candidate set, independently of business weights."""
    nodes, labels = intersections(net)
    xy = project(np.column_stack([net.lon[nodes], net.lat[nodes]]))
    pts = shapely.points(xy)

    def hit(shapes: gpd.GeoSeries) -> np.ndarray:
        a, b = shapely.STRtree(shapes.array).query(pts, predicate="within")
        match = np.full(len(pts), -1)
        match[a] = b
        match[np.flatnonzero(np.bincount(a, minlength=len(pts)) > 1)] = -1
        return match

    tr = hit(land.geometry)
    zn = hit(zones.geometry)
    valid = (tr >= 0) & (zn >= 0)
    area_names = land.borough.to_numpy()
    unit_xy = units[["x", "y"]].to_numpy()
    candidates = []
    selected = []
    choices: list[int] = []
    with threadpool_limits(limits=1):
        for b, borough in enumerate(BOROUGHS.values()):
            use = area_names[units.tract.to_numpy()] == borough
            km = KMeans(n_clusters=count, n_init=12, random_state=42 + b)
            km.fit(unit_xy[use], sample_weight=units.population.to_numpy()[use])
            index = np.flatnonzero(valid & (area_names[tr] == borough))
            coords = km.cluster_centers_
            for x, y in coords[np.lexsort((coords[:, 1], coords[:, 0]))]:
                order = np.argsort(np.hypot(xy[index, 0] - x, xy[index, 1] - y), kind="stable")
                for idx in index[order]:
                    if all(np.linalg.norm(xy[idx] - xy[prev]) >= 750 for prev in choices):
                        break
                else:
                    raise ValueError("Could not select separated named intersections")
                choices.append(idx)
                node = int(nodes[idx])
                row = zones.iloc[zn[idx]]
                tract = land.iloc[tr[idx]]
                selected.append(node)
                candidates.append(
                    {
                        "id": int(net.ids[node]),
                        "node": node,
                        "name": labels[node],
                        "point": list(net.xy(node)),
                        "area": borough,
                        "zone": int(row.zone_id),
                        "zone_name": row["name"],
                        "tract": tract.geoid,
                        "centre_distance_m": round(float(np.linalg.norm(xy[idx] - [x, y])), 1),
                        "pickups": float(volume[zn[idx]]),
                        "housing": {
                            k: float(tract[k]) if np.isfinite(tract[k]) else None
                            for k in (
                                "median_age",
                                "median_income",
                                "median_gross_rent",
                                "median_gross_rent_moe",
                                "households",
                                "workers",
                                "transit_commuters",
                            )
                        },
                    }
                )
    return candidates, np.array(selected), xy[valid]


def snap(net: Network, xy: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    eligible = project(np.column_stack([net.lon[net.core], net.lat[net.core]]))
    gap, i = cKDTree(eligible).query(xy)
    return net.core[i], gap
