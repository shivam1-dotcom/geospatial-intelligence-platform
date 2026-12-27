import hashlib
import io
from types import SimpleNamespace

import httpx
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from geomind.ingestion import ranged
from geomind.ingestion.ranged import Remote, scan

ETAG = '"v3"'
TLC = "https://d37ci6vzurychx.cloudfront.net/trip-data/fhvhv_tripdata_2024-01.parquet"


@pytest.fixture(scope="module")
def body():
    # Deliberate deterministic unit fixture with several row groups, including null zone IDs.
    n = 40000
    times = np.datetime64("2024-01-01T03:00:00", "us") + np.arange(n) * np.timedelta64(1, "m")
    frame = pa.table(
        {
            "pickup_datetime": times,
            "dropoff_datetime": times + np.timedelta64(5, "m"),
            "PULocationID": pa.array(
                [None if i % 501 == 0 else 1 + i % 263 for i in range(n)], type=pa.int32()
            ),
            "DOLocationID": np.ones(n, dtype=np.int32),
            "trip_miles": np.ones(n),
            "base_passenger_fare": np.full(n, 8.25),
        }
    )
    handle = io.BytesIO()
    pq.write_table(frame, handle, row_group_size=7000, compression=None)
    assert len(handle.getvalue()) > ranged.TAIL
    return handle.getvalue()


def server(body, mutate=None):
    def dispatch(request):
        assert str(request.url) == TLC
        if request.method == "HEAD":
            return httpx.Response(200, headers={"ETag": ETAG, "Content-Length": str(len(body))})
        assert request.headers["if-match"] == ETAG
        assert request.headers["accept-encoding"] == "identity"
        a, b = (int(x) for x in request.headers["range"].removeprefix("bytes=").split("-"))
        h = {"Content-Range": f"bytes {a}-{b}/{len(body)}", "ETag": ETAG}
        if mutate:
            bad = mutate(a, b, h)
            if bad is not None:
                return bad
        return httpx.Response(206, headers=h, content=body[a : b + 1])

    return httpx.Client(transport=httpx.MockTransport(dispatch))


def test_grouped_scan_reconstructs_original_digest_and_projection(body):
    accepted = []
    digest = hashlib.sha256(body).hexdigest()
    with server(body) as client:
        result = scan(
            client,
            "fhvhv",
            "2024-01",
            ["pickup_datetime", "PULocationID"],
            accepted.append,
            expected_sha256=digest,
        )
    expected = pq.read_table(io.BytesIO(body), columns=["pickup_datetime", "PULocationID"])
    assert pa.Table.from_batches(accepted).equals(expected)
    assert result["row_groups"] == 6
    assert result["sha256"] == digest and result["bytes"] == len(body)
    assert result["largest_span"] < len(body) / 4
    assert max(b.num_rows for b in accepted) <= 7000


def test_range_cannot_silently_download_whole_file_or_switch_version(body):
    seen = []

    def change(a, b, h):
        seen.append(a)
        if len(seen) == 3:
            return httpx.Response(412)

    calls = []
    with server(body, change) as client, pytest.raises(ValueError, match="object changed"):
        scan(client, "fhvhv", "2024-01", ["PULocationID"], calls.append)
    assert len(calls) == 1
    for status in (200, 206):
        with (
            server(
                body, lambda a, b, h, code=status: httpx.Response(code, content=b"short")
            ) as client,
            pytest.raises(ValueError, match="range headers"),
        ):
            scan(client, "fhvhv", "2024-01", ["PULocationID"], calls.append)


def test_range_retry_does_not_duplicate_an_observation(body, monkeypatch):
    monkeypatch.setattr(ranged.time, "sleep", lambda _: None)
    attempts = []

    def busy(a, b, h):
        attempts.append(a)
        if len(attempts) == 2:
            return httpx.Response(503)

    calls = []
    with server(body, busy) as client:
        receipt = scan(client, "fhvhv", "2024-01", ["PULocationID"], calls.append)
    assert attempts[1:3] == [0, 0]
    assert len(calls) == 6 and sum(c.num_rows for c in calls) == 40000
    assert receipt["sha256"] == hashlib.sha256(body).hexdigest()


def test_reject_bad_hash_oversize_and_trailer(body, monkeypatch):
    with server(body) as client, pytest.raises(ValueError, match="digest"):
        scan(client, "fhvhv", "2024-01", ["PULocationID"], lambda _: None, expected_sha256="f" * 64)
    with server(body[:-5] + b"xxxxx") as client, pytest.raises(ValueError, match="footer"):
        scan(client, "fhvhv", "2024-01", ["PULocationID"], lambda _: None)
    with server(body) as client, pytest.raises(ValueError, match="budget"):
        Remote(TLC, len(body), ETAG).span(client, 7, 4)
    with pytest.raises(ValueError, match="start"):
        ranged.ranges(SimpleNamespace(num_row_groups=0), 0)
    monkeypatch.setattr(ranged, "MAX_GROUP", 100000)
    with pytest.raises(ValueError, match="oversize"):
        ranged.ranges(pq.read_metadata(io.BytesIO(body)), len(body))


def test_window_is_bounded():
    view = ranged.ByteWindow(b"data", 4, 12)
    assert view.seek(-8, 2) == 4
    assert view.read(4) == b"data" and view.tell() == 8
    with pytest.raises(ValueError, match="exceeds"):
        view.read(1)
    with pytest.raises(ValueError, match="seek"):
        view.seek(13)
    view.close()
    assert view.closed
