"""Read the verified origin and timestamp only. Public monthly records have no arrival log."""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import duckdb

from geomind.config import NY
from geomind.io import checksum, read_json
from geomind.streaming.events import WINDOW, Event, Trip


def trips(silver: Path, study: dict, start: datetime, stop: datetime) -> Iterator[Event]:
    """Scan one monthly partition at a time and emit a bounded, chronologically ordered batch."""
    if start.tzinfo is None or stop.tzinfo is None:
        raise ValueError("Supply two timezone-aware instants")
    first = start.astimezone(UTC)
    end = stop.astimezone(UTC)
    if not 0 < (end - first).total_seconds() <= 7 * 86400:
        raise ValueError("Read up to seven elapsed days per replay job")
    month = first.astimezone(NY).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    available = {row["month"]: row for row in study["sources"]}
    zone_ids = set(study["zone_ids"])
    if first < datetime.fromisoformat(study["start_utc"]) or end > datetime.fromisoformat(
        study["start_utc"]
    ) + timedelta(seconds=study["bins"] * WINDOW):
        raise ValueError("Replay outside the installed study")
    while month.astimezone(UTC) < end:
        tag = month.strftime("%Y-%m")
        root = silver / f"month={tag}"
        version = read_json(root / "trips.json")
        source = root / "trips.parquet"
        expected = available.get(tag)
        if (
            not expected
            or version["month"] != tag
            or version["version"] != "yellow-silver-1"
            or version["accepted"] != expected["accepted"]
            or version["input"] != expected["input"]
            or checksum(source) != version["sha256"]
        ):
            raise ValueError(f"Partition {tag} is inconsistent with the selected study")
        with duckdb.connect(config={"threads": 1, "memory_limit": "192MB"}) as db:
            cursor = db.execute(
                """
              SELECT row_id,pickup_utc,origin FROM read_parquet(?,hive_partitioning=false)
              WHERE pickup_utc>=? AND pickup_utc<? ORDER BY pickup_utc,row_id
            """,
                [str(source), first.replace(tzinfo=None), end.replace(tzinfo=None)],
            )
            while chunk := cursor.fetchmany(2048):
                for row_id, naive, origin in chunk:
                    if origin not in zone_ids:
                        continue
                    stamp = naive.replace(tzinfo=UTC)
                    period = int(stamp.timestamp() // WINDOW)
                    # Close this quarter, then wait one additional quarter.
                    release = datetime.fromtimestamp((period + 2) * WINDOW, UTC)
                    yield Event(
                        study=study["dataset"],
                        source="nyc-tlc-yellow-silver",
                        key=f"{tag}:{row_id}",
                        occurred_at=stamp,
                        available_at=release,
                        data=Trip(zone=origin),
                    )
        month = (month + timedelta(days=32)).replace(day=1)
