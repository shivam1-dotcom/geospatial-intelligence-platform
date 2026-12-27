"""Historical publications and durable consumer administration."""

import json
import os
from collections import Counter
from collections.abc import Iterable, Iterator
from datetime import UTC, datetime
from enum import StrEnum
from itertools import groupby
from pathlib import Path
from time import monotonic, sleep
from typing import TYPE_CHECKING, Literal, cast

import typer

from geomind.config import Settings

if TYPE_CHECKING:
    from geomind.streaming.events import Event

app = typer.Typer(
    help="Replay a study or consume a local or Kafka event log.", no_args_is_help=True
)
STATE = Path("runs/stream.sqlite")
TOPIC = "geomind-nyc"


class Transport(StrEnum):
    LOCAL = "local"
    KAFKA = "kafka"


class Source(StrEnum):
    ARCHIVE = "archive"
    TRIPS = "trips"


def emit(result: dict) -> None:
    typer.echo(json.dumps(result, default=str, allow_nan=False))


def schedule(
    source: Source,
    bundle: Path,
    start: str,
    steps: int,
    horizon: Literal[15, 30, 60],
    model: str | None,
) -> Iterator["Event"]:
    from backend.snapshot import Snapshot
    from geomind.streaming.archive import QUARTER, Archive
    from geomind.streaming.pickups import trips

    issue = datetime.fromisoformat(start)
    if issue.tzinfo is None or issue.timestamp() % 900:
        raise ValueError("Use an ISO quarter-hour timestamp with UTC offset")
    issue = issue.astimezone(UTC)
    data = Snapshot(bundle)
    events: Iterator[Event]
    if source == Source.ARCHIVE:
        archive = Archive(data)
        first = archive.index(issue)
        if first + steps > len(data.pickups):
            raise ValueError("The last requested frame is outside the study")
        events = (e for i in range(first, first + steps) for e in archive.events(i, horizon, model))
    else:
        if model is not None or horizon != 15:
            raise ValueError("Only archive frames have forecast options")
        events = trips(
            Settings().home / "silver" / "yellow", data.meta, issue, issue + steps * QUARTER
        )
    yield from events


def paced(events: Iterable["Event"], speed: int | None) -> Iterator[Iterable["Event"]]:
    """Flush each release to the transport before waiting for the next one."""
    if speed is None:
        yield events
        return
    if speed not in (1, 10, 60, 360):
        raise ValueError("Choose 1, 10, 60 or 360 times historical speed")
    clock = None
    for when, batch in groupby(events, key=lambda e: e.available_at):
        if clock is None:
            clock = monotonic()
            first_stamp = when
        target = clock + (when - first_stamp).total_seconds() / speed
        sleep(max(0, target - monotonic()))
        yield batch


@app.command()
def publish(
    start: str = typer.Option(
        ..., help="ISO issue time for archive, pickup quarter for trips. Include the UTC offset."
    ),
    steps: int = typer.Option(1, min=1, max=672, help="Number of elapsed quarters, up to 7 days."),
    source: Source = Source.ARCHIVE,
    transport: Transport = Transport.LOCAL,
    topic: str = TOPIC,
    state: Path = STATE,
    bundle: Path | None = None,
    horizon: int = 15,
    model: str | None = None,
    speed: int | None = typer.Option(
        None, help="Optional 1, 10, 60 or 360. Default sends without waiting."
    ),
) -> None:
    """Emit new historical events in release order. Raw trips require verified silver data."""
    from geomind.streaming.kafka import Broker, send
    from geomind.streaming.store import Store

    if horizon not in (15, 30, 60):
        raise typer.BadParameter("Expected 15, 30 or 60 minutes")
    path = bundle or Path(os.environ.get("GEOMIND_BUNDLE", "data/sample/nyc"))
    result: dict = dict(
        historical=True,
        transport=transport,
        source=source,
        topic=topic,
        start=start,
        steps=steps,
        speed=speed,
    )
    try:
        stream = schedule(source, path, start, steps, cast(Literal[15, 30, 60], horizon), model)
        if transport == Transport.KAFKA:
            broker = Broker()
            totals: Counter[int] = Counter()
            for batch in paced(stream, speed):
                totals.update(send(broker, topic, batch)["partitions"])
            result.update(acknowledged=sum(totals.values()), partitions=dict(totals))
        else:
            with Store(state) as db:
                result["acknowledged"] = sum(
                    db.publish(topic, batch) for batch in paced(stream, speed)
                )
    except (ValueError, FileNotFoundError, RuntimeError) as exc:
        raise typer.BadParameter(str(exc)) from exc
    emit(result)


@app.command()
def consume(
    transport: Transport = Transport.LOCAL,
    topic: str = TOPIC,
    state: Path = STATE,
    reader: str = "study",
    limit: int = typer.Option(10000, min=1, max=10000000),
    batch: int = typer.Option(500, min=1, max=1000),
    idle: float = typer.Option(10.0, min=0.1, max=600),
    lateness: int = typer.Option(1800, min=0, max=604800),
) -> None:
    """Process up to a bounded count. Use the same reader and state file to resume."""
    from geomind.streaming.kafka import Broker, drain
    from geomind.streaming.store import Channel, Store

    with Store(state) as db:
        sink = db.consumer(reader, lateness_s=lateness)
        if transport == Transport.KAFKA:
            result = drain(Broker(), topic, sink, limit=limit, batch_size=batch, idle_s=idle)
        else:
            counts: Counter[str] = Counter()
            n = 0
            while n < limit and (records := sink.pending(topic, min(batch, limit - n))):
                counts.update(sink.apply(Channel(topic), records))
                n += len(records)
            result = dict(received=n, counts=dict(counts), idle=n < limit)
        emit(result | {"offsets": sink.status()})


@app.command()
def inspect(
    state: Path = typer.Option(STATE, exists=True, dir_okay=False),
    reader: str = "study",
    kind: str | None = None,
    limit: int = typer.Option(25, min=1, max=10000),
    offset: int = typer.Option(0, min=0),
) -> None:
    """Inspect committed windows, their watermarks and partition offsets."""
    from geomind.streaming.store import Store

    with Store(state) as db:
        row = db.db.execute("SELECT lateness_s FROM consumers WHERE reader=?", (reader,)).fetchone()
        if row is None:
            raise typer.BadParameter("Unknown reader")
        sink = db.consumer(reader, lateness_s=row[0])
        emit(
            dict(
                reader=reader,
                lateness_s=row[0],
                offsets=sink.status(),
                windows=sink.intervals(kind=kind, limit=limit, offset=offset),
            )
        )
