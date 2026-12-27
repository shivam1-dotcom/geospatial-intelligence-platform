"""Restart, event-time, exactly-once effects and privacy at the sink."""

import json
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from pydantic import ValidationError

from geomind.streaming.events import (
    Event,
    Position,
    Prediction,
    Review,
    Traffic,
    Trip,
    Warning,
    Weather,
    ZoneCount,
    parse,
)
from geomind.streaming.store import Channel, Delivery, Retryable, Store

T = datetime(2024, 6, 18, 12, tzinfo=UTC)
LOCAL = Channel("study")


def sample(key: str = "a", second: int = 0, zone: int = 1, data=None) -> Event:
    t = T + timedelta(seconds=second)
    return Event(
        study="nyc-release",
        source="tlc",
        key=key,
        occurred_at=t,
        available_at=t + timedelta(minutes=30),
        data=data or Trip(zone=zone),
    )


@pytest.mark.parametrize(
    ("value", "name"),
    [
        (Trip(zone=1), "pickups"),
        (ZoneCount(zone=2, pickups=0, arrivals=None), "pickups"),
        (
            Position(vehicle="sample", simulated=True, path="osm", lon=-74.0, lat=40.6),
            "simulated_positions",
        ),
        (
            Prediction(
                zone=132,
                model="v1",
                run="abc",
                horizon=15,
                lower=0,
                expected=8,
                upper=15,
                observed_through=T - timedelta(minutes=15),
            ),
            "expected_v1_15_abc",
        ),
        (Warning(code="missing", entity="72"), "warning_missing"),
        (Review(zone=170, method="ensemble", direction="lower", observed=4), "flag_lower"),
        (Traffic(link="1012", speed_mph=1.0, seconds=35.0, samples=1), "travel_seconds"),
        (Weather(gauge="G", day="2024-06-17", precipitation_mm=2.0), "daily_precipitation_mm"),
    ],
)
def test_protocol_roundtrip(value, name):
    event = sample(data=value)
    assert parse(event.wire()) == event
    assert event.measurement()[1] == name
    assert len(event.identity()) == 64
    payload = event.model_dump(mode="json")
    with pytest.raises(ValidationError):
        parse(json.dumps(payload | {"schema_version": 2}).encode())
    with pytest.raises(ValidationError):
        parse(json.dumps(payload | {"private": "token"}).encode())


def test_temporal_and_geographic_validation():
    with pytest.raises(ValidationError):
        sample(
            data=Prediction(
                zone=5,
                horizon=15,
                model="m",
                run="r",
                expected=4,
                lower=1,
                upper=7,
                observed_through=T,
            )
        )
    with pytest.raises(ValidationError):
        Prediction(
            zone=5, horizon=15, model="m", run="r", expected=4, lower=1, upper=2, observed_through=T
        )
    with pytest.raises(ValidationError):
        sample(second=1, data=ZoneCount(zone=1, pickups=8, arrivals=7))
    with pytest.raises(ValidationError):
        Position(vehicle="x", simulated=False, lon=-74.0, lat=40.5, path="demo")
    with pytest.raises(ValidationError):
        Trip(zone=265)
    with pytest.raises(ValidationError):
        Trip(zone="132")
    with pytest.raises(ValidationError):
        Event.model_validate(sample().model_dump() | {"available_at": T - timedelta(seconds=1)})
    with pytest.raises(ValidationError):
        Event.model_validate(sample().model_dump() | {"occurred_at": datetime(2024, 6, 1)})
    with pytest.raises(ValidationError):
        Event.model_validate(
            sample(data=ZoneCount(zone=3, pickups=9, arrivals=7)).model_dump()
            | {"available_at": T + timedelta(minutes=29)}
        )
    with pytest.raises(ValueError):
        parse(b"x" * 17000)


def test_restart_and_retry(tmp_path: Path):
    path = tmp_path / "log.sqlite"
    first = sample()
    with Store(path) as db:
        n = db.publish("study", [first, sample("b"), sample("c", 500, 2), first])
        assert n == 4
        consumer = db.consumer("a")
        rows = consumer.pending("study")
        assert consumer.checkpoint(LOCAL) == -1
        attempts = []

        def fail():
            attempts.append(1)
            raise Retryable()

        pauses = []
        with pytest.raises(Retryable):
            consumer.apply(LOCAL, rows, before_commit=fail, sleep=pauses.append)
        assert pauses == [0.025, 0.05] and len(attempts) == 3
        assert (
            not consumer.status()
            and not consumer.intervals()
            and consumer.last(LOCAL, first) is None
        )
        assert consumer.checkpoint(LOCAL) == -1

        def succeed():
            if attempts:
                attempts.clear()
                raise Retryable()

        assert consumer.apply(LOCAL, rows[:2], before_commit=succeed, sleep=pauses.append) == {
            "accepted": 2,
            "retries": 1,
        }
        assert consumer.checkpoint(LOCAL) == rows[1].offset
    with Store(path) as db:
        again = db.consumer("a")
        assert again.pending("study") == rows[2:]
        # Broker redelivery of an unacknowledged batch may overlap the committed prefix.
        assert again.apply(LOCAL, rows) == {
            "recovered": 2,
            "duplicate": 1,
            "accepted": 1,
            "retries": 0,
        }
        assert again.apply(LOCAL, rows)["recovered"] == 4
        assert again.drain("study") == {}
        assert [r["amount"] for r in again.intervals()] == [2, 1]
        assert again.status()[0]["accepted"] == 3
        assert db.consumer("b").drain("study", batch_size=1)["accepted"] == 3
        with pytest.raises(ValueError, match="fresh"):
            db.consumer("a", lateness_s=2)


def test_watermark_excludes_only_closed_windows_and_never_rewinds():
    with Store() as store:
        c = store.consumer("demand", lateness_s=900)
        latest = sample("b", 1800)
        store.publish(
            "study",
            [
                sample("a", 899),
                latest,
                sample("c", 900),
                sample("d", 899),
                sample("e", 1799),
                sample("f", 0, data=Warning(code="gap", entity="A")),
            ],
        )
        assert c.drain("study") == {"accepted": 5, "late": 1, "retries": 0}
        data = c.intervals(kind="trip")
        assert [r["amount"] for r in data] == [1, 2, 1]
        assert [r["closed"] for r in data] == [True, False, False]
        assert c.last(LOCAL, sample()) == latest
        assert not c.intervals(kind="quality")[0]["closed"]
        assert c.seal(LOCAL, T + timedelta(hours=1)) == 2
        assert all(r["closed"] for r in c.intervals())
        store.publish("study", [sample("a", 899), sample("g", 2700)])
        assert c.drain("study") == {"duplicate": 1, "late": 1, "retries": 0}
        assert len(c.intervals(limit=1, offset=1)) == 1


def test_conflicting_ids_bad_schema_and_partition_state():
    with Store() as store:
        c = store.consumer("reader")
        first = Channel("a", "kafka", 0)
        other = Channel("a", "kafka", 1)
        a = sample()
        result = c.apply(
            first,
            [
                Delivery(0, a.wire()),
                Delivery(2, sample(zone=2).wire()),
                Delivery(3, b'{"sensitive":"not an event"}'),
                Delivery(4, b""),
            ],
        )
        assert result == {"invalid": 2, "conflict": 1, "accepted": 1, "retries": 0}
        assert (
            c.apply(other, [Delivery(0, a.wire()), Delivery(1, sample("early", -3600).wire())])[
                "duplicate"
            ]
            == 1
        )
        assert (c.checkpoint(first), c.checkpoint(other)) == (4, 1)
        assert all(
            "sensitive" not in str(tuple(r)) for r in store.db.execute("SELECT * FROM quarantine")
        )
        for batch in ([], [Delivery(1, b""), Delivery(1, b"")], [Delivery(-1, b"")]):
            with pytest.raises(ValueError):
                c.apply(other, batch)
        with pytest.raises(ValueError):
            c.intervals(limit=99999)
        with pytest.raises(ValueError):
            c.pending("a", 0)
        with pytest.raises(ValueError):
            store.publish("a", [b"1" * 70000])
        with pytest.raises(ValueError):
            c.seal(first, datetime(2024, 1, 1))
        with pytest.raises(ValueError):
            Channel("../bad")
        with pytest.raises(ValueError):
            Channel("topic", "local", 1)
        with pytest.raises(ValueError):
            store.consumer("new", lateness_s=-1)
        with pytest.raises(sqlite3.OperationalError):
            c.apply(
                first,
                [Delivery(5, a.wire())],
                before_commit=lambda: store.db.execute("select * from missing"),
            )
        assert c.checkpoint(first) == 4
