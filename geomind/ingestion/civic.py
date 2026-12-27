"""Small NYC extracts with fixed fields, independent counts and checks for concurrent updates."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlencode

import httpx

from geomind.config import STUDIES, Settings
from geomind.ingestion import open_nyc as nyc
from geomind.ingestion.registry import Source, acquire, resolve
from geomind.io import fingerprint, read_json, write_json
from geomind.lake.clock import month_bounds

START = "2024-01-01"
END = "2024-07-01"
DOT = "NYC Department of Transportation"
VERSION = "nyc-civic-1"
RECEIPT = "sources.json"


@dataclass(frozen=True)
class Asset:
    key: str
    code: str
    provider: str
    refresh: str
    spatial: str
    fields: dict[str, str]
    order: str
    time: str = ""

    @property
    def periods(self) -> list[str]:
        return STUDIES["full"].months if self.time else ["inventory"]

    @property
    def temporal(self) -> str:
        return "Local " + self.time if self.time else "Current inventory only"

    @property
    def catalog(self) -> Source:
        return nyc.catalog(self.code, self.provider, "civic-" + self.key)

    def window(self, period: str) -> str:
        if not self.time:
            if period != "inventory":
                raise ValueError("Inventory has no historical month")
            return "1=1"
        if period == "study":
            return f"{self.time} >= '{START}T00:00:00' AND {self.time} < '{END}T00:00:00'"
        if period not in self.periods:
            raise ValueError("Outside city archive window")
        start, end = month_bounds(period)
        return f"{self.time} >= '{start}T00:00:00' AND {self.time} < '{end}T00:00:00'"

    def rows(self, period: str) -> Source:
        if period not in self.periods:
            raise ValueError("Unsupported city data partition")
        return nyc.export(
            self.code,
            "civic-" + self.key + "-" + period,
            self.provider,
            period,
            self.spatial,
            self.temporal,
            self.refresh,
            VERSION,
            tuple(self.fields),
            self.window(period),
            self.order,
        )

    def control(self) -> Source:
        params = {
            "$select": "count(*) as n",
            "$where": self.window("study" if self.time else "inventory"),
        }
        if self.time:
            group = "date_extract_m(" + self.time + ")"
            params.update(
                {"$select": group + " as m,count(*) as n", "$group": group, "$order": "m"}
            )
        return Source(
            "civic-" + self.key + "-control.json",
            f"{nyc.DOMAIN}/resource/{self.code}.json?{urlencode(params)}",
            self.provider,
            nyc.TERMS,
            self.provider + ", NYC Open Data",
            "January-June 2024" if self.time else "Current inventory",
            "Citywide",
            "Partition counts",
            self.refresh,
            VERSION,
        )

    def verify_control(self, path: Path) -> dict:
        result = read_json(path)
        if len(result) != len(self.periods):
            raise ValueError("Unexpected number of city control totals")
        expected = {}
        for row, period in zip(result, self.periods, strict=True):
            if self.time and int(row["m"]) != int(period[-2:]):
                raise ValueError("Missing or repeated month in control")
            n = int(row["n"])
            if not 0 < n < nyc.CAP:
                raise ValueError("Empty or excessive city control total")
            expected[period] = n
        return {"rows": len(result), "expected": expected}


CRASHES = Asset(
    "crashes",
    "h9gi-nx95",
    "NYC Police Department",
    "Daily",
    "Police report position where available",
    {
        "collision_id": "text",
        "crash_date": "calendar_date",
        "crash_time": "text",
        "latitude": "number",
        "longitude": "number",
        "number_of_persons_injured": "number",
        "number_of_persons_killed": "number",
        "number_of_pedestrians_injured": "number",
        "number_of_cyclist_injured": "number",
    },
    "collision_id",
    "crash_date",
)

PERMITS = Asset(
    "permits",
    "bkfu-528j",
    "NYC Office of Citywide Event Coordination and Management",
    "As needed",
    "Event borough",
    {
        "event_id": "number",
        "start_date_time": "calendar_date",
        "end_date_time": "calendar_date",
        "event_borough": "text",
        "street_closure_type": "text",
        "event_type": "text",
    },
    "event_id,start_date_time,end_date_time,event_borough,street_closure_type,event_type",
    "start_date_time",
)

METERS = Asset(
    "meters",
    "693u-uax6",
    DOT,
    "Weekly",
    "Meter inventory position",
    {
        "objectid": "text",
        "meter_number": "text",
        "lat": "number",
        "long": "number",
        "status": "text",
        "facility": "text",
    },
    "objectid",
)
FACILITIES = Asset(
    "facilities",
    "ji82-xba5",
    "NYC Department of City Planning",
    "Every 6 months",
    "Facility or program position",
    {
        "uid": "text",
        "latitude": "number",
        "longitude": "number",
        "facgroup": "text",
    },
    "uid",
)
BLOCKS = Asset(
    "blockfaces",
    "e7yp-wx55",
    DOT,
    "Monthly",
    "Block face summarized by reported borough",
    dict.fromkeys(("pay_by_cel", "borough", "vehicle_ty", "meter_rate"), "text"),
    "pay_by_cel",
)
ASSETS = (CRASHES, PERMITS, METERS, FACILITIES, BLOCKS)


def acquire_asset(cfg: Settings, client: httpx.Client, asset: Asset, refresh: bool = False) -> dict:
    metadata = nyc.metadata(cfg, client, asset.catalog, asset.fields, refresh)
    touched = metadata["schema"]["source_update"]
    if type(touched) is not int or touched <= 0:
        raise ValueError("Missing catalog update time")
    control = acquire(cfg.home, asset.control(), asset.verify_control, client, refresh=refresh)
    counts = control["schema"]["expected"]
    parts = {}
    for period in asset.periods:
        entry = nyc.download_table(cfg, client, asset.rows(period), tuple(asset.fields), refresh)
        if entry["schema"]["rows"] != counts[period]:
            raise ValueError("Source and control counts disagree. Retry a full refresh.")
        parts[period] = entry
    # During a live read the underlying inventory could have been swapped mid-scan.
    # Read-only rebuilds use verified_inputs below and never contact a remote service.
    again = client.get(asset.catalog.url)
    again.raise_for_status()
    if again.json().get("rowsUpdatedAt") != touched:
        raise ValueError(f"NYC source changed for {asset.key}. Retry with --refresh.")
    return {
        "asset": asset.code,
        "catalog": metadata,
        "source_update": datetime.fromtimestamp(touched, UTC).isoformat(),
        "control": control,
        "parts": parts,
        "total": sum(counts.values()),
    }


def verified_inputs(home: Path) -> dict:
    record = read_json(home / "civic" / RECEIPT)
    if (
        record["id"] != fingerprint({k: v for k, v in record.items() if k != "id"})
        or record["version"] != VERSION
        or set(record["assets"]) != {x.key for x in ASSETS}
    ):
        raise ValueError("Incompatible civic source manifest")
    for spec in ASSETS:
        item = record["assets"][spec.key]
        if item["asset"] != spec.code or list(sorted(item["parts"])) != spec.periods:
            raise ValueError("Unexpected civic asset or period")
        for source, rec in [
            (spec.catalog, item["catalog"]),
            (spec.control(), item["control"]),
            *((spec.rows(m), item["parts"][m]) for m in spec.periods),
        ]:
            path = resolve(home, source)
            if (
                rec["sha256"] != path.parent.name
                or rec["url"] != source.url
                or rec["name"] != source.name
            ):
                raise ValueError("Civic source has changed since acquisition")
        expected = spec.verify_control(resolve(home, spec.control()))
        if (
            item["control"]["schema"] != expected
            or sum(expected["expected"].values()) != item["total"]
        ):
            raise ValueError("City control manifest mismatch")
        for m in spec.periods:
            p = item["parts"][m]["schema"]
            if p["rows"] != expected["expected"][m] or p["fields"] != list(spec.fields):
                raise ValueError("Civic partition changed")
    return record


def download(cfg: Settings, refresh: bool = False) -> dict:
    path = cfg.home / "civic" / RECEIPT
    if path.exists() and not refresh:
        return verified_inputs(cfg.home)
    with nyc.connection() as client:
        items = {a.key: acquire_asset(cfg, client, a, refresh) for a in ASSETS}
    rec = {"version": VERSION, "assets": items}
    write_json(path, {**rec, "id": fingerprint(rec)})
    return verified_inputs(cfg.home)
