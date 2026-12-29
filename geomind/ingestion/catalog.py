"""Publish a portable, validated index of source receipts without local paths or credentials."""

import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import asdict, fields
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import parse_qsl, urlsplit

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

from geomind.ingestion.registry import Source, receipt, resolve
from geomind.io import fingerprint, read_json, verify_bundle, write_json
from geomind.lake.service_counts import validate_receipt

Category = Literal[
    "Mobility",
    "Streets",
    "Traffic",
    "Census",
    "City records",
    "Weather",
    "Environment",
    "Satellite",
]
Scope = Literal["file", "gzip", "window", "stream"]
Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
Text = Annotated[str, Field(min_length=1, max_length=500)]
VERSION = "source-register-1"
RULES: dict[Scope, str] = {
    "file": "Stored source file",
    "gzip": "Gzip archive of a decoded response",
    "window": "Extracted GeoTIFF window",
    "stream": "Complete remote file read in byte ranges",
}

# Thumbnails, signed asset links and unvalidated query parameters are never exported.
HOSTS = frozenset(
    {
        "data.cityofnewyork.us",
        "www2.census.gov",
        "api.census.gov",
        "s-media.nyc.gov",
        "e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com",
        "d37ci6vzurychx.cloudfront.net",
        "landsateuwest.blob.core.windows.net",
        "noaa-ghcn-pds.s3.amazonaws.com",
        "planetarycomputer.microsoft.com",
        "earth-search.aws.element84.com",
        "prd-tnm.s3.amazonaws.com",
        "ai4edataeuwest.blob.core.windows.net",
        "aqs.epa.gov",
        "previous-runs-api.open-meteo.com",
        "download.geofabrik.de",
        "archive-api.open-meteo.com",
    }
)
PARAMETERS = frozenset(
    {
        "$select",
        "$where",
        "$order",
        "$limit",
        "$group",
        "latitude",
        "longitude",
        "hourly",
        "start_date",
        "end_date",
        "models",
        "timezone",
        "precipitation_unit",
    }
)


def public_link(value: str) -> str:
    parsed = urlsplit(value)
    if (
        parsed.scheme != "https"
        or parsed.netloc not in HOSTS
        or parsed.fragment
        or any(c.isspace() or c == "\\" for c in value)
        or any(
            k not in PARAMETERS
            for k, _ in parse_qsl(parsed.query, keep_blank_values=True, strict_parsing=True)
        )
    ):
        raise ValueError("A receipt contains an unapproved URL")
    return value


class Asset(BaseModel):
    """An allowlist of public fields. Source-specific audit structures stay in the lake."""

    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)
    category: Category
    title: Text
    name: Text
    provider: Text
    url: Text
    catalog_url: Text | None = None
    license: Text
    attribution: Text
    acquired_at: AwareDatetime
    period: Text
    spatial_resolution: Text
    temporal_resolution: Text
    schema_version: Text
    quality: Literal["schema_verified"]
    refresh: Text
    scope: Scope
    bytes: int = Field(gt=0, strict=True)
    sha256: Digest
    rows: int | None = Field(default=None, ge=0, strict=True)
    fields: tuple[Text, ...] = ()

    @field_validator("url", "catalog_url")
    @classmethod
    def check_url(cls, value: str | None) -> str | None:
        return public_link(value) if value is not None else None

    @field_validator("name")
    @classmethod
    def filename(cls, value: str) -> str:
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]+", value):
            raise ValueError("Expected a single public filename")
        return value

    @model_validator(mode="after")
    def check_scope(self) -> "Asset":
        if self.scope == "window" and (not self.catalog_url or not self.name.endswith(".tif")):
            raise ValueError("Missing source item for imagery window")
        if self.scope == "stream" and (self.rows is None or not self.name.endswith(".parquet")):
            raise ValueError("Expected a scanned Parquet file")
        if self.scope == "gzip" and not self.name.endswith(".gz"):
            raise ValueError("Expected a compressed asset")
        return self


def describe(source: Source) -> tuple[Category, str]:
    name = source.name
    key = source.schema_version
    if key.startswith("tlc-"):
        labels = {
            "fhvhv": "High-volume for-hire trips",
            "yellow": "Yellow taxi trips",
            "green": "Green taxi trips",
            "taxi": "Taxi zone lookup" if name.endswith(".csv") else "Taxi zone boundaries",
        }
        return "Mobility", labels[name.split("_")[0]]
    if key.startswith("osm-"):
        return "Streets", "New York street and place extract"
    if name.startswith("civic-"):
        label = {
            "blockfaces": "Metered block faces",
            "crashes": "Reported collisions",
            "facilities": "City facilities",
            "meters": "Parking meters",
            "permits": "Event permits",
        }[name.split("-")[1]]
        return "City records", label + (
            " metadata" if "catalog" in name else " control totals" if "control" in name else ""
        )
    if name.startswith("dot-"):
        label = (
            "Traffic recorder counts"
            if "atr" in name
            else "Roadway geometry"
            if "geometry" in name
            else "Link control totals"
            if "totals" in name
            else "Traffic speeds"
        )
        return "Traffic", label + (" metadata" if "catalog" in name else "")
    if key.startswith(("acs-", "tiger-", "pluto-")):
        return "Census", (
            "Tax lots"
            if key.startswith("pluto-")
            else "Census boundaries"
            if key.startswith("tiger-")
            else "ACS data dictionary"
            if "-group-" in key
            else "ACS estimates"
        )
    if key.startswith(("sentinel-", "landsat-", "io-lulc-")):
        title = (
            "Sentinel-2"
            if key.startswith("sentinel-")
            else "Landsat"
            if key.startswith("landsat-")
            else "Land cover"
        )
        return "Satellite", title + (" scene" if "-stac-" in key else " window")
    if key.startswith(("ghcnd-", "open-meteo-", "previous-day")):
        title = (
            "Station directory"
            if "-fixed-" in key
            else "Station observations"
            if key.startswith("ghcnd-")
            else "Archived precipitation forecast"
            if key.startswith("previous-")
            else "Historical weather estimates"
        )
        return "Weather", title
    if key.startswith("3dep-"):
        return "Environment", "Elevation tile" + (" metadata" if "-xml-" in key else "")
    if key.startswith("epa-"):
        return "Environment", "Daily PM2.5"
    if name.startswith("flood-"):
        title = "Flood events" if "events" in name else "Flood sensors"
        return "Environment", title + (" metadata" if "catalog" in name else "")
    raise ValueError("Assign the new source to a study area before publishing")


def asset(record: dict) -> Asset:
    source = Source(**{field.name: record[field.name] for field in fields(Source)})
    category, title = describe(source)
    scope: Scope = "file"
    details = record["schema"]
    if record.get("mode") == "complete_ranged_scan":
        scope = "stream"
    elif record.get("encoding") == "gzip":
        scope = "gzip"
    elif "-window-" in source.schema_version:
        scope = "window"
        title += f" · {details['band']}"
    names = details.get("fields", details.get("retained_fields", details.get("observed", ())))
    if not isinstance(names, (dict, list, tuple)):
        names = ()
    return Asset(
        category=category,
        title=title,
        **asdict(source),
        acquired_at=record["acquired_at"],
        bytes=record["bytes"],
        quality=record["quality"],
        scope=scope,
        sha256=record["sha256"],
        rows=details.get("rows"),
        fields=tuple(names),
        catalog_url=details.get("item_url") if scope == "window" else None,
    )


class Register(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    version: Literal["source-register-1"] = "source-register-1"
    dataset: str = Field(pattern=r"^[a-f0-9]{16}$")
    id: str = Field(pattern=r"^[a-f0-9]{16}$")
    assets: tuple[Asset, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def check(self) -> "Register":
        names = [a.name for a in self.assets]
        if len(names) != len(set(names)) or names != sorted(names):
            raise ValueError("Expected sorted, distinct source names")
        if self.id != fingerprint(self.model_dump(mode="json", exclude={"id"})):
            raise ValueError("Changed source register")
        return self

    def summary(self) -> dict:
        return {
            "dataset": self.dataset,
            "id": self.id,
            "count": len(self.assets),
            "providers": len({a.provider for a in self.assets}),
            "categories": dict(sorted(Counter(a.category for a in self.assets).items())),
            "scopes": dict(sorted(Counter(a.scope for a in self.assets).items())),
            "bytes": sum(a.bytes for a in self.assets),
        }


def check_inputs(reg: Register, meta: dict) -> None:
    checks = {a.sha256: a for a in reg.assets}
    if reg.dataset != meta["dataset"]:
        raise ValueError("Source register belongs to another study")
    for month in meta["sources"]:
        item = checks.get(month["input"])
        if (
            not item
            or item.name != f"yellow_tripdata_{month['month']}.parquet"
            or item.period != month["month"]
            or item.rows != month["raw"]
        ):
            raise ValueError("Monthly pickup source missing or inconsistent")


def load(bundle: Path, meta: dict) -> Register:
    result = Register.model_validate_json((bundle / "register.json").read_bytes())
    check_inputs(result, meta)
    return result


def verified_receipts(home: Path) -> list[dict]:
    """Read each receipt only after verifying its data and colocated copy."""
    records = []
    for path in sorted((home / "manifests").glob("*.json")):
        record = read_json(path)
        source = Source(**{field.name: record[field.name] for field in fields(Source)})
        if path != receipt(home, source):
            raise ValueError("Receipt filename mismatch")
        raw = resolve(home, source)
        if read_json(raw.with_name(raw.name + ".json")) != record:
            raise ValueError("Source receipt differs from its bronze copy")
        records.append(record)
    return records


def collect(home: Path, bundle: Path, meta: dict) -> Register:
    """Check all retained bytes and any published service receipts before indexing."""
    return from_receipts(verified_receipts(home), bundle, meta)


def from_receipts(records: Iterable[dict], bundle: Path, meta: dict) -> Register:
    """Reconstruct a register from receipt metadata. Use collect for a full byte audit."""
    index: dict[str, Asset] = {}
    for record in records:
        entry = asset(record)
        if entry.name in index:
            raise ValueError("Duplicate source receipt")
        index[entry.name] = entry
    if (bundle / "services/manifest.json").is_file():
        comparison = verify_bundle(bundle / "services", ("counts.npz",))
        if comparison["dataset"] != meta["dataset"]:
            raise ValueError("Service records belong to another study")
        for kind, months in comparison["partitions"].items():
            for month, part in months.items():
                validate_receipt(part, month, kind)
                item = asset(part["source"])
                if item.sha256 != comparison["sources"][kind][month]:
                    raise ValueError("Source does not match release digest")
                if item.scope == "stream":
                    index.setdefault(item.name, item)
                if item.name not in index or index[item.name].sha256 != item.sha256:
                    raise ValueError("Missing or changed service source")
    rows = [index[k].model_dump(mode="json") for k in sorted(index)]
    payload = {"version": VERSION, "dataset": meta["dataset"], "assets": rows}
    reg = Register.model_validate({**payload, "id": fingerprint(payload)})
    check_inputs(reg, meta)
    return reg


def publish(home: Path, bundle: Path, verify_only: bool = False) -> dict:
    meta = read_json(bundle / "snapshot.json")
    reg = collect(home, bundle, meta)
    if not verify_only:
        write_json(bundle / "register.json", reg.model_dump(mode="json"))
    if load(bundle, meta) != reg:
        raise ValueError("Register does not match available source receipts")
    return reg.summary()
