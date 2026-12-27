"""Raw source verification, broker bounds and optional real delivery tests."""

import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import duckdb
import pytest
from pydantic import ValidationError

from geomind.io import checksum, write_json
from geomind.streaming.events import Event, Trip
from geomind.streaming.kafka import Broker, drain, send
from geomind.streaming.pickups import trips
from geomind.streaming.store import Store

JUNE = datetime(2024, 6, 1, 4, tzinfo=UTC)


def sources(root: Path) -> dict:
    study = dict(
        start_utc=(JUNE - timedelta(days=2)).isoformat(),
        bins=96 * 10,
        dataset="synthetic",
        sources=[],
        zone_ids=[1, 2],
    )
    for tag, hour in (("2024-05", 3), ("2024-06", 4)):
        path = root / f"month={tag}" / "trips.parquet"
        path.parent.mkdir()
        with duckdb.connect(config={"threads": 1}) as db:
            db.execute("CREATE TABLE t(row_id BIGINT, pickup_utc TIMESTAMP, origin INTEGER)")
            base = datetime(2024, 6, 1, hour)
            db.executemany(
                "INSERT INTO t VALUES (?,?,?)",
                [(3, base + timedelta(minutes=1), 2), (1, base, 1), (4, base, 264), (2, base, 2)],
            )
            db.execute("COPY t TO ? (FORMAT PARQUET)", [str(path)])
        m = dict(month=tag, accepted=4, input=f"input-{tag}")
        write_json(
            path.with_suffix(".json"), m | dict(version="yellow-silver-1", sha256=checksum(path))
        )
        study["sources"].append(m)
    return study


def test_local_month_boundaries_ordering_release_and_hash(tmp_path: Path):
    study = sources(tmp_path)
    start = JUNE - timedelta(hours=1)
    end = JUNE + timedelta(minutes=1)
    records = list(trips(tmp_path, study, start, end))
    assert [e.key for e in records] == [
        "2024-05:1",
        "2024-05:2",
        "2024-05:3",
        "2024-06:1",
        "2024-06:2",
    ]
    assert records[0].available_at == records[2].available_at == start + timedelta(minutes=30)
    assert records[-1].available_at == JUNE + timedelta(minutes=30)
    assert records[-1].data == Trip(zone=2)
    with pytest.raises(ValidationError, match="delayed"):
        Event.model_validate(
            records[2].model_dump() | dict(available_at=start + timedelta(minutes=29))
        )
    for a, b in [
        (start, start),
        (start, JUNE + timedelta(days=7)),
        (start.replace(tzinfo=None), end),
        (start - timedelta(days=2), end),
    ]:
        with pytest.raises(ValueError):
            list(trips(tmp_path, study, a, b))
    (tmp_path / "month=2024-06" / "trips.parquet").write_bytes(b"malformed")
    with pytest.raises(ValueError, match="inconsistent"):
        list(trips(tmp_path, study, JUNE, end))


def test_require_tls_and_mask_credentials():
    with pytest.raises(ValidationError, match="TLS"):
        Broker(bootstrap="localhost:9092,broker.example.org:9093", protocol="PLAINTEXT")
    with pytest.raises(ValidationError, match="SASL_SSL"):
        Broker(protocol="SSL", username="reader", password="hidden")
    with pytest.raises(ValidationError, match="together"):
        Broker(protocol="SASL_SSL", username="reader", password=None)
    tls = Broker(
        bootstrap="example.org:9093",
        protocol="SASL_SSL",
        username="user",
        password="hidden",
        ca="trust.pem",
    )
    assert "hidden" not in repr(tls)
    assert tls.options()["sasl.password"] == "hidden"
    assert tls.options()["ssl.ca.location"] == "trust.pem"


@pytest.mark.optional
@pytest.mark.skipif(
    os.getenv("GEOMIND_TEST_KAFKA") != "1", reason="Requires disposable Kafka broker"
)
def test_real_broker_recovery(tmp_path: Path):
    pytest.importorskip("confluent_kafka")
    b = Broker()
    assert b.bootstrap.split(":")[0] in {"127.0.0.1", "localhost", "kafka", "redpanda"}
    topic = "geomind-test-" + uuid4().hex[:12]
    events = list(trips(tmp_path, sources(tmp_path), JUNE, JUNE + timedelta(minutes=2)))
    assert send(b, topic, events)["acknowledged"] == 3

    def fail():
        raise InterruptedError("consumer failure")

    state = tmp_path / "sink.sqlite"
    with Store(state) as store, pytest.raises(InterruptedError):
        drain(b, topic, store.consumer(topic), limit=2, after_local_commit=fail, idle_s=20)
    with Store(state) as store:
        c = store.consumer(topic)
        response = drain(b, topic, c, limit=3, idle_s=20)
        assert response["counts"] == dict(recovered=2, accepted=1, retries=0)
        assert sum(r["amount"] for r in c.intervals()) == 3
    with Store() as blank, pytest.raises(RuntimeError, match="ahead of local state"):
        drain(b, topic, blank.consumer(topic), limit=1, idle_s=15)
