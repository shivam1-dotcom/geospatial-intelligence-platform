"""Verified ACS five-year summary tables and matching TIGER/Line tracts and water."""

import gzip
from dataclasses import dataclass
from functools import partial
from pathlib import Path

import httpx
import pyogrio

from geomind.config import Settings
from geomind.ingestion.cartography import CENSUS
from geomind.ingestion.registry import Source, acquire
from geomind.io import fingerprint, read_json, write_json

PROVIDER = "U.S. Census Bureau"
ATTRIBUTION = "U.S. Census Bureau, 2018–2022 American Community Survey five-year estimates and 2022 TIGER/Line"
RIGHTS = (
    "US federal statistical data, 17 USC 105 https://www.copyright.gov/title17/92chap1.html#105"
)
BASE = "https://www2.census.gov/programs-surveys/acs/summary_file/2022/table-based-SF/data/5YRData"
NYC = ("36005", "36047", "36061", "36081", "36085")
TRACTS = 2327


@dataclass(frozen=True)
class Table:
    columns: int
    length: int
    fields: dict[int, str]


# The national response lengths refer to the uncompressed 30 October 2023 files.
TABLES = {
    "B01003": Table(1, 18398036, {1: "population"}),
    "B11001": Table(9, 45942171, {1: "households", 2: "family_households"}),
    "B19013": Table(1, 17952276, {1: "median_income"}),
    "B01002": Table(3, 26799282, {1: "median_age"}),
    "B08301": Table(21, 88508035, {1: "workers", 10: "transit_commuters", 21: "work_at_home"}),
    "B25064": Table(1, 17221201, {1: "median_gross_rent"}),
    "B23025": Table(
        7, 40150536, {1: "age_16_plus", 3: "civilian_labor_force", 4: "employed", 5: "unemployed"}
    ),
}


def acs(group: str, definition: bool = False) -> Source:
    if group not in TABLES:
        raise ValueError("Unknown ACS group")
    filename = f"acsdt5y2022-{group.lower()}.dat"
    return Source(
        f"acs5-2022-{group}.json" if definition else filename + ".gz",
        f"https://api.census.gov/data/2022/acs/acs5/groups/{group}.json"
        if definition
        else f"{BASE}/{filename}",
        PROVIDER,
        RIGHTS,
        ATTRIBUTION,
        "2018–2022",
        "variable dictionary" if definition else "national, select NYC tracts",
        "five-year period estimate, 90% MOE",
        "annual",
        "acs-2022-group-v1" if definition else "acs-2022-table-v1",
    )


def geography(county: str | None = None) -> Source:
    if county is not None and county not in NYC:
        raise ValueError("Study counties only")
    name = "tl_2022_36_tract.zip" if county is None else f"tl_2022_{county}_areawater.zip"
    layer = "TRACT" if county is None else "AREAWATER"
    return Source(
        name,
        f"{CENSUS}/TIGER2022/{layer}/{name}",
        PROVIDER,
        RIGHTS,
        ATTRIBUTION,
        "2022",
        "Census tract" if county is None else "area-water polygon",
        "vintage",
        "annual",
        "tiger-2022-v1",
    )


def inspect_definition(path: Path, *, group: str) -> dict:
    definitions = read_json(path).get("variables", {})
    expected = TABLES[group]
    schema = {}
    for i, field in expected.fields.items():
        key = f"{group}_{i:03}"
        pair = [definitions.get(key + kind, {}) for kind in ("E", "M")]
        if not pair[0].get("label", "").startswith("Estimate") or not pair[1].get(
            "label", ""
        ).startswith("Margin of Error"):
            raise ValueError(f"Missing variable pair {key}")
        schema[field] = {
            "concept": pair[0]["concept"],
            "label": pair[0]["label"],
            "estimate": key + "E",
            "moe": key + "M",
        }
    if (
        len([f for f in definitions if f.startswith(group + "_") and f.endswith("E")])
        != expected.columns
    ):
        raise ValueError("ACS variable count changed")
    return schema


def header(group: str) -> list[str]:
    fields = [
        f"{group}_{kind}{i:03}" for i in range(1, TABLES[group].columns + 1) for kind in ("E", "M")
    ]
    return ["GEO_ID", *fields]


def inspect_table(path: Path, *, group: str) -> dict:
    names = header(group)
    prefixes = tuple(("1400000US" + county).encode() for county in NYC)
    ids = set()
    with gzip.open(path, "rb") as stream:
        if stream.readline().decode("utf-8-sig").strip().split("|") != names:
            raise ValueError(f"Wrong column order for {group}")
        count = 0
        for line in stream:
            count += 1
            if line.count(b"|") != len(names) - 1:
                raise ValueError(f"Unexpected ACS width on data line {count}")
            if line.startswith(prefixes):
                key = line.split(b"|", 1)[0]
                if key in ids or len(key) != 20 or not key[9:].isdigit():
                    raise ValueError(f"Invalid or duplicate NYC geography in {group}")
                ids.add(key)
        size = stream.tell()
    if size != TABLES[group].length or len(ids) != TRACTS:
        raise ValueError(
            f"Incomplete or revised {group}, got {size} bytes and {len(ids)} NYC tracts"
        )
    return {
        "fields": names,
        "bytes_original": size,
        "rows": count,
        "nyc": len(ids),
        "ids_hash": fingerprint(sorted(key.decode() for key in ids)),
    }


def inspect_geo(path: Path) -> dict:
    meta = pyogrio.read_info(path)
    cols = set(meta["fields"])
    expected = {"ALAND", "AWATER", "MTFCC", "INTPTLAT", "INTPTLON"}
    expected.update(
        {"HYDROID"} if "areawater" in path.name else {"GEOID", "TRACTCE", "STATEFP", "COUNTYFP"}
    )
    if (
        meta["crs"] != "EPSG:4269"
        or not expected <= cols
        or meta["geometry_type"] not in {"Polygon", "MultiPolygon"}
    ):
        raise ValueError("Unexpected TIGER geography")
    return {
        "fields": sorted(cols),
        "crs": meta["crs"],
        "geometry": meta["geometry_type"],
        "features": meta["features"],
    }


def download(cfg: Settings, refresh: bool = False, mirror: Path | None = None) -> dict:
    """A mirror, if supplied, may contain any subset of the exact source archives."""
    cfg.init()
    receipts = {}
    with httpx.Client(
        timeout=150,
        follow_redirects=True,
        headers={"User-Agent": "GeoMindAI/0.1 historical tract analysis"},
    ) as client:

        def get(src: Source, inspect, compress: bool = False) -> None:
            local = mirror / src.name if mirror else None
            if local is not None and not local.is_file():
                local = None
            receipts[src.name] = acquire(
                cfg.home, src, inspect, client, refresh=refresh, local=local, pack_gzip=compress
            )

        for code in (None, *NYC):
            get(geography(code), inspect_geo)
        for group in TABLES:
            get(acs(group, True), partial(inspect_definition, group=group))
            get(acs(group), partial(inspect_table, group=group), True)
    keys = {receipts[acs(group).name]["schema"]["ids_hash"] for group in TABLES}
    if len(keys) != 1:
        raise ValueError("Different tract keys across tables")
    result = {
        "id": fingerprint({k: v["sha256"] for k, v in receipts.items()}),
        "files": receipts,
        "summary": {
            "tables": len(TABLES),
            "tracts": TRACTS,
            "counties": list(NYC),
            "archives": len(receipts),
            "bytes": sum(row["bytes"] for row in receipts.values()),
        },
    }
    write_json(cfg.home / "silver" / "census" / "downloads.json", result)
    return result
