"""Tiny test fixtures for the multi-service panel, independent of the shipped real data."""

from datetime import datetime

import httpx
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from geomind.config import Settings
from geomind.ingestion.registry import acquire, receipt
from geomind.ingestion.tlc import columns, inspect_trips, trip_source
from geomind.io import read_json, write_json
from geomind.lake.service_counts import SERVICES, Counts, partition, validate


def batch(kind, rows):
    names = columns(kind)
    return pa.record_batch(
        {
            names["pickup"]: pa.array(
                [datetime.fromisoformat(t) if t else None for t, _ in rows], type=pa.timestamp("us")
            ),
            names["origin"]: pa.array([z for _, z in rows], type=pa.int64()),
        }
    )


@pytest.mark.parametrize("kind", SERVICES)
def test_service_clocks(kind):
    x = Counts("2024-03", kind)
    x.add(
        batch(
            kind,
            [
                (None, None),
                ("2024-02-29T23:59:59", -1),
                ("2024-03-10T01:59:59", 263),
                ("2024-03-10T02:05", 1),
                ("2024-03-10T02:40", 264),
                ("2024-03-10T03:00", 1),
            ],
        )
    )
    x.add(
        batch(
            kind,
            [
                ("2024-03-10T03:00", 1),
                ("2024-03-31T23:59:59", 7),
                ("2024-04-01T00:00", 7),
                ("2024-03-20", None),
                ("2024-03-14", 265),
            ],
        )
    )
    x.check(11)
    assert x.rejected == {
        "missing_pickup": 1,
        "outside_partition": 2,
        "unresolved_pickup_clock": 2,
        "unmapped_pickup": 2,
    }
    assert x.counts.shape == (743, 263)
    assert (x.counts[217, 262], x.counts[218, 0], x.counts[-1, 6]) == (1, 2, 1)
    with pytest.raises(ValueError, match="Incomplete"):
        x.check(12)
    x = Counts("2024-11", kind)
    x.add(
        batch(
            kind, [("2024-11-03T00:59:59", 12), ("2024-11-03T01:01", 13), ("2024-11-03T02:00", 14)]
        )
    )
    x.check(3)
    assert x.counts.shape == (721, 263) and x.rejected["unresolved_pickup_clock"] == 1
    assert x.counts[48, 11] == x.counts[51, 13] == 1
    assert x.counts[49:51].sum() == 0


def register(cfg, kind, client):
    month = "2024-01"
    src = trip_source(month, kind)
    path = cfg.home / "unit.parquet"
    names = columns(kind)
    dt = np.array(
        ["2024-01-24T19:08", "2024-01-24T19:09", "2024-01-01T00:00", "2024-02-01T00:00"],
        "datetime64[us]",
    )
    table = pa.table(
        {
            names["pickup"]: dt,
            names["dropoff"]: dt + np.timedelta64(5, "m"),
            names["origin"]: [7, 7, 1, 264],
            names["destination"]: [10, 23, 5, 9],
            names["fare"]: [2.0, 5.0, 3.0, 4.0],
            names["miles"]: [2.0, 5.0, 3.0, 4.0],
        }
    )
    pq.write_table(table, path, row_group_size=2)
    return acquire(cfg.home, src, lambda path: inspect_trips(path, kind), client, local=path)


def test_monthly_cache_and_pins(tmp_path):
    cfg = Settings(home=tmp_path)
    month, kind = "2024-01", "green"
    with httpx.Client(transport=httpx.MockTransport(lambda _: pytest.fail("offline"))) as client:
        with pytest.raises(FileNotFoundError, match="ranged"):
            partition(cfg, kind, month, client)
        info = register(cfg, kind, client)
        with pytest.raises(ValueError, match="digest"):
            partition(cfg, kind, month, client, expected="f" * 64)
        rec, table = partition(cfg, kind, month, client, expected=info["sha256"])
        assert rec["accepted"] == 3 and rec["excluded"]["outside_partition"] == 1
        assert table[23 * 24 + 19, 6] == 2 and table[0, 0] == 1
        assert partition(cfg, kind, month, client)[0] == rec
        with pytest.raises(ValueError, match="digest"):
            partition(cfg, kind, month, client, expected="0" * 64)
        for matrix in [table[:, :-1], table.astype(float), -table]:
            with pytest.raises(ValueError, match="Inconsistent"):
                validate(rec, matrix, month, kind)
        with pytest.raises(ValueError, match="Inconsistent"):
            validate({**rec, "accepted": 1}, table, month, kind)
        file = tmp_path / "service-counts" / kind / (month + ".npz")
        file.write_bytes(b"changed")
        with pytest.raises(ValueError, match="cache changed"):
            partition(cfg, kind, month, client)
        assert partition(cfg, kind, month, client, refresh=True)[0]["id"] == rec["id"]
        manifest = receipt(cfg.home, trip_source(month, kind))
        write_json(manifest, {**read_json(manifest), "schema": {}})
        with pytest.raises(ValueError, match="schema changed"):
            partition(cfg, kind, month, client, refresh=True)
