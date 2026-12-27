"""Verify and scan immutable TLC Parquet files while retaining one row group at a time."""

from __future__ import annotations

import hashlib
import io
import re
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from typing import Any

import httpx
import pyarrow as pa
import pyarrow.parquet as pq

from geomind.ingestion.tlc import Kind, inspect_metadata, trip_source

TAIL = 262_144
MAX_GROUP = 64 * 1024 * 1024
BATCH = 65536


class ByteWindow:
    """Expose one downloaded span using the original physical offsets expected by Arrow."""

    mode = "rb"
    closed = False

    def __init__(self, block: bytes, start: int, length: int):
        self.block = block
        self.start = start
        self.length = length
        self.position = start

    def tell(self) -> int:
        return self.position

    def seek(self, offset: int, whence: int = 0) -> int:
        position = (0, self.position, self.length)[whence] + offset
        if not 0 <= position <= self.length:
            raise ValueError("Invalid Parquet seek")
        self.position = position
        return position

    def read(self, size: int = -1) -> bytes:
        stop = self.length if size < 0 else min(self.position + size, self.length)
        begin = self.position - self.start
        if begin < 0 or stop - self.start > len(self.block):
            raise ValueError("Read exceeds the verified row group window")
        self.position = stop
        return self.block[begin : stop - self.start]

    def close(self) -> None:
        self.closed = True


@dataclass(frozen=True)
class Remote:
    url: str
    size: int
    etag: str

    def span(self, client: httpx.Client, first: int, stop: int) -> bytes:
        if not 0 <= first < stop <= self.size or stop - first > MAX_GROUP:
            raise ValueError("Parquet byte range exceeds scan budget")
        expected = f"bytes {first}-{stop - 1}/{self.size}"
        for attempt in range(3):
            try:
                with client.stream(
                    "GET",
                    self.url,
                    headers={
                        "Range": f"bytes={first}-{stop - 1}",
                        "Accept-Encoding": "identity",
                        "If-Match": self.etag,
                    },
                ) as response:
                    if response.status_code == 412:
                        raise ValueError("Remote object changed during scan")
                    response.raise_for_status()
                    headers = response.headers
                    if (
                        response.status_code != 206
                        or headers.get("content-range") != expected
                        or headers.get("etag") != self.etag
                        or headers.get("content-encoding", "identity") != "identity"
                        or headers.get("content-length") != str(stop - first)
                    ):
                        raise ValueError("Missing or inconsistent Parquet range headers")
                    block = response.read()
                    if len(block) != stop - first:
                        raise ValueError("Incomplete Parquet row group")
                    return block
            except httpx.HTTPError as exc:
                if attempt == 2 or (
                    isinstance(exc, httpx.HTTPStatusError)
                    and exc.response.status_code not in (429, 500, 502, 503, 504)
                ):
                    raise
                time.sleep(2**attempt)
        raise RuntimeError("Unreachable")


def ranges(metadata: pq.FileMetaData, size: int) -> list[tuple[int, int]]:
    """Validate contiguous row groups before downloading projected columns by original offset."""
    starts = []
    ends = []
    for i in range(metadata.num_row_groups):
        group = metadata.row_group(i)
        columns = [group.column(j) for j in range(group.num_columns)]
        if not columns or any(col.file_path for col in columns):
            raise ValueError("Expected a self-contained Parquet object")
        first = [col.dictionary_page_offset or col.data_page_offset for col in columns]
        starts.append(min(first))
        ends.append(max(p + c.total_compressed_size for p, c in zip(first, columns, strict=True)))
    if not starts or starts[0] < 4:
        raise ValueError("Invalid Parquet data start")
    spans = list(zip([0, *starts[1:]], [*starts[1:], size], strict=True))
    for (start, stop), end in zip(spans, ends, strict=True):
        if not start < end <= stop or stop - start > MAX_GROUP:
            raise ValueError("Interleaved or oversize row groups. Use a full local download.")
    return spans


def scan(
    client: httpx.Client,
    kind: Kind,
    month: str,
    names: list[str],
    consume: Callable[[pa.RecordBatch], None],
    *,
    expected_sha256: str | None = None,
) -> dict[str, Any]:
    """Pass batches to in-memory accumulators. Publish them only after the final digest check."""
    source = trip_source(month, kind)
    start = time.perf_counter()
    response = client.head(source.url, headers={"Accept-Encoding": "identity"})
    response.raise_for_status()
    etag = response.headers.get("etag", "")
    size = int(response.headers.get("content-length", "0"))
    if size < 12 or not re.fullmatch(r'"[\x21\x23-\x7e]+"', etag):
        raise ValueError("Need a declared length and strong ETag for a ranged scan")
    remote = Remote(source.url, size, etag)
    tail = remote.span(client, max(0, size - TAIL), size)
    if tail[-4:] != b"PAR1" or int.from_bytes(tail[-8:-4], "little") + 8 > len(tail):
        raise ValueError("Parquet footer exceeds the scan budget or is incomplete")
    metadata = pq.read_metadata(io.BytesIO(tail))
    info = inspect_metadata(metadata, kind)
    chunks = ranges(metadata, size)
    digest = hashlib.sha256()
    count = 0
    for i, (begin, end) in enumerate(chunks):
        block = tail[begin:end] if len(tail) == size else remote.span(client, begin, end)
        if begin == 0 and not block.startswith(b"PAR1"):
            raise ValueError("Unexpected Parquet header")
        if end == size and not block.endswith(tail[-min(len(block), len(tail)) :]):
            raise ValueError("Inconsistent trailer")
        digest.update(block)
        with (
            pa.PythonFile(ByteWindow(block, begin, size), mode="r") as buf,
            pq.ParquetFile(buf, metadata=metadata, pre_buffer=False) as file,
        ):
            for batch in file.iter_batches(
                batch_size=BATCH, row_groups=[i], columns=names, use_threads=False
            ):
                consume(batch)
                count += batch.num_rows
        del block, buf, file
    sha = digest.hexdigest()
    if count != info["rows"] or (expected_sha256 is not None and expected_sha256 != sha):
        raise ValueError("Parquet row count or source digest mismatch")
    return asdict(source) | {
        "sha256": sha,
        "schema": info,
        "bytes": size,
        "acquired_at": datetime.now(UTC).isoformat(),
        "seconds": round(time.perf_counter() - start, 3),
        "quality": "schema_verified",
        "mode": "complete_ranged_scan",
        "row_groups": len(chunks),
        "etag": etag,
        "largest_span": max(end - begin for begin, end in chunks),
    }
