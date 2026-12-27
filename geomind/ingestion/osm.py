"""ODbL geodata in a separate derived database, with a reproducible vintage."""

from pathlib import Path

import httpx

from geomind.config import Settings
from geomind.ingestion.registry import Source, acquire
from geomind.io import checksum

SHA256 = "04304c5191be19dd7b7c8ea0614615d389c28db93d40e28e3d8daae910144a54"
TIMESTAMP = "2024-01-01T21:21:15Z"
SOURCE = Source(
    "new-york-240101.osm.pbf",
    "https://download.geofabrik.de/north-america/us/new-york/new-york-240101.osm.pbf",
    "OpenStreetMap contributors, Geofabrik extract",
    "Open Database License 1.0 https://opendatacommons.org/licenses/odbl/1-0/",
    "© OpenStreetMap contributors https://www.openstreetmap.org/copyright",
    TIMESTAMP,
    "New York State OSM nodes, ways and relations, WGS84",
    "Snapshot",
    "Frozen historical archive",
    "osm-pbf-v1",
)
BOUNDS = (-74.266, 40.482, -73.695, 40.925)


def inspect(path: Path) -> dict:
    import osmium as osm

    if path.stat().st_size != 436144592 or checksum(path) != SHA256:
        raise ValueError("Use the exact Geofabrik January 2024 state archive")
    with osm.io.Reader(str(path), osm.osm.NOTHING) as reader:
        header = reader.header()
        if header.get("osmosis_replication_timestamp") != TIMESTAMP:
            raise ValueError("Unrecognized OSM vintage")
        return {
            "timestamp": TIMESTAMP,
            "generator": header.get("generator"),
            "extent": str(header.box()),
            "project_bounds": BOUNDS,
            "observed": [
                "node.id",
                "location",
                "way.nodes",
                "highway",
                "maxspeed",
                "oneway",
                "name",
                "amenity",
                "restriction",
                "relation.members.from",
                "relation.members.via",
                "relation.members.to",
            ],
        }


def download(cfg: Settings, local: Path | None = None, refresh: bool = False) -> dict:
    with httpx.Client(
        timeout=180, follow_redirects=True, headers={"User-Agent": "GeoMindAI/0.1 geospatial-study"}
    ) as client:
        return acquire(cfg.home, SOURCE, inspect, client, refresh=refresh, local=local)
