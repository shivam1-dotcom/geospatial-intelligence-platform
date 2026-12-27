"""Bounded, schema-verified NYC Open Data exports with content-addressed raw storage."""

import csv
import gzip
import re
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlencode

import httpx

from geomind.config import Settings
from geomind.ingestion.registry import Source, acquire, resolve
from geomind.io import read_json

TERMS = (
    "NYC Open Data public use terms https://cityofnewyork.github.io/opendatatsm/publicpolicies.html"
)
DOMAIN = "https://data.cityofnewyork.us"
CAP = 100000


def catalog(asset: str, provider: str, name: str) -> Source:
    if not re.fullmatch(r"[a-z0-9]{4}-[a-z0-9]{4}", asset):
        raise ValueError("Invalid NYC asset identifier")
    return Source(
        name + "-catalog.json",
        f"{DOMAIN}/api/views/{asset}.json",
        provider,
        TERMS,
        provider,
        "Current metadata for historical archive",
        "Dataset schema",
        "Catalog entry",
        "Before refresh",
        "soda-metadata-v1",
    )


def metadata(
    cfg: Settings,
    client: httpx.Client,
    source: Source,
    fields: dict[str, str],
    refresh: bool = False,
) -> dict:
    def inspect(path: Path) -> dict:
        d = read_json(path)
        if source.url != f"{DOMAIN}/api/views/{d['id']}.json" or d.get("provenance") != "official":
            raise ValueError("Unexpected Open Data catalog owner or ID")
        mapped = {c["fieldName"]: c["dataTypeName"] for c in d["columns"]}
        missing = [key for key, dtype in fields.items() if mapped.get(key) != dtype]
        if missing:
            raise ValueError(f"NYC catalog column mismatch in {missing}")
        return {
            "title": d["name"],
            "dataset": d["id"],
            "fields": mapped,
            "source_update": d.get("rowsUpdatedAt"),
            "metadata_license": d.get("licenseId"),
            "metadata": d.get("metadata", {}).get("custom_fields", {}),
        }

    result = acquire(cfg.home, source, inspect, client, refresh=refresh)
    if any(result["schema"]["fields"].get(k) != t for k, t in fields.items()):
        raise ValueError("Cached schema is incompatible with the requested fields")
    return result


def export(
    asset: str,
    name: str,
    provider: str,
    period: str,
    spatial: str,
    temporal: str,
    refresh: str,
    version: str,
    columns: tuple[str, ...],
    where: str,
    order: str,
) -> Source:
    """Only call with fixed, reviewed dataset definitions. Never expose a query string to the UI."""
    catalog(asset, provider, name)
    params = {"$select": ",".join(columns), "$where": where, "$order": order, "$limit": str(CAP)}
    return Source(
        name + ".csv.gz",
        f"{DOMAIN}/resource/{asset}.csv?{urlencode(params)}",
        provider,
        TERMS,
        provider + ", NYC Open Data",
        period,
        spatial,
        temporal,
        refresh,
        version,
    )


def inspect_table(path: Path, columns: tuple[str, ...], *, nonempty: bool = True) -> dict:
    with gzip.open(path, "rt", encoding="utf-8-sig", newline="") as src:
        reader = csv.reader(src, strict=True)
        if tuple(next(reader, ())) != columns:
            raise ValueError(f"Unexpected CSV fields for {path.name}")
        count = 0
        for row in reader:
            if len(row) != len(columns):
                raise ValueError(f"Malformed record at CSV line {reader.line_num}")
            count += 1
        if count >= CAP:
            raise ValueError("Open Data response reached the cap. Split the requested period.")
        if nonempty and not count:
            raise ValueError("No rows returned for required historical period")
        return {"rows": count, "fields": list(columns), "cap": CAP}


def download_table(
    cfg: Settings,
    client: httpx.Client,
    source: Source,
    columns: tuple[str, ...],
    refresh: bool = False,
    *,
    nonempty: bool = True,
    local: Path | None = None,
) -> dict:
    return acquire(
        cfg.home,
        source,
        lambda path: inspect_table(path, columns, nonempty=nonempty),
        client,
        refresh=refresh,
        pack_gzip=True,
        local=local,
    )


@contextmanager
def table(home: Path, source: Source) -> Iterator[csv.DictReader]:
    with gzip.open(resolve(home, source), "rt", encoding="utf-8-sig", newline="") as stream:
        yield csv.DictReader(stream, strict=True)


def connection() -> httpx.Client:
    return httpx.Client(
        timeout=120,
        follow_redirects=True,
        headers={"User-Agent": "GeoMindAI/0.1 historical spatial research"},
    )
