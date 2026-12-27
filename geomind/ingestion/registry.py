"""Small content-addressed lake. Manifests contain public URLs only."""

import gzip
import shutil
import tempfile
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from geomind.io import checksum, read_json, staged, write_json


@dataclass(frozen=True)
class Source:
    name: str
    url: str
    provider: str
    license: str
    attribution: str
    period: str
    spatial_resolution: str
    temporal_resolution: str
    refresh: str
    schema_version: str

    def __post_init__(self) -> None:
        if Path(self.name).name != self.name or self.name in ("", ".", "..") or "\\" in self.name:
            raise ValueError("Require a simple asset name")
        if not self.url.startswith("https://"):
            raise ValueError("Require HTTPS")


def receipt(home: Path, source: Source) -> Path:
    return home / "manifests" / (source.name + ".json")


def resolve(home: Path, source: Source, *, verify: bool = True) -> Path:
    meta = read_json(receipt(home, source))
    if meta["url"] != source.url or meta["schema_version"] != source.schema_version:
        raise ValueError(f"Source specification changed for {source.name}. Refresh this asset.")
    digest = meta["sha256"]
    if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
        raise ValueError("Invalid manifest checksum")
    path = home / "bronze" / digest / source.name
    if (
        not path.is_file()
        or path.stat().st_size != meta["bytes"]
        or (verify and checksum(path) != digest)
    ):
        raise ValueError(f"Integrity check failed for {source.name}. Restore the original bytes.")
    return path


def acquire(
    home: Path,
    source: Source,
    inspect: Callable[[Path], dict[str, Any]],
    client: httpx.Client,
    *,
    refresh: bool = False,
    attempts: int = 3,
    local: Path | None = None,
    pack_gzip: bool = False,
) -> dict[str, Any]:
    manifest = receipt(home, source)
    if manifest.exists() and not refresh:
        resolve(home, source)
        return read_json(manifest)
    start = time.perf_counter()
    # stage in a unique location and never replace a raw file with different bytes
    if attempts < 1:
        raise ValueError("At least one attempt required")
    (home / "tmp").mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=home / "tmp") as scratch:
        tmp = Path(scratch) / source.name
        for attempt in range(attempts):
            if local is not None:
                # Work on a copy so an editable import can never mutate a bronze hard link.
                if not local.is_file() or not local.stat().st_size:
                    raise ValueError("Local source is missing or empty")
                shutil.copyfile(local, tmp)
                break
            try:
                with client.stream("GET", source.url) as response:
                    response.raise_for_status()
                    size = 0
                    with tmp.open("wb") as handle:
                        if pack_gzip:
                            # Preserve exact decoded bytes. Fix the gzip envelope to make reruns stable.
                            with gzip.GzipFile(
                                filename="", fileobj=handle, mode="wb", mtime=0, compresslevel=3
                            ) as archive:
                                for chunk in response.iter_bytes(chunk_size=256 * 1024):
                                    size += len(chunk)
                                    archive.write(chunk)
                        else:
                            for chunk in response.iter_bytes(chunk_size=1024 * 1024):
                                size += len(chunk)
                                handle.write(chunk)
                    if not size:
                        raise ValueError("Empty download")
                break
            except (httpx.HTTPError, ValueError):
                if attempt + 1 == attempts:
                    raise
                time.sleep(2**attempt)
        details = inspect(tmp)
        digest = checksum(tmp)
        raw = home / "bronze" / digest / source.name
        raw.parent.mkdir(parents=True, exist_ok=True)
        if raw.exists() and checksum(raw) != digest:
            raise ValueError(f"Corrupt object at {raw}. Restore before retrying.")
        if not raw.exists():
            # Hard link publishes immutable content atomically on the same volume.
            try:
                raw.hardlink_to(tmp)
            except FileExistsError:
                if checksum(raw) != digest:
                    raise ValueError("Concurrent checksum conflict") from None
            except OSError:
                with staged(raw) as temp_copy:
                    shutil.copyfile(tmp, temp_copy)
        result = asdict(source) | {
            "acquired_at": datetime.now(UTC).isoformat(),
            "sha256": digest,
            "bytes": raw.stat().st_size,
            "quality": "schema_verified",
            "seconds": round(time.perf_counter() - start, 3),
            "schema": details,
        }
        if pack_gzip:
            result["encoding"] = "gzip"
            result["content"] = "Lossless original response bytes after HTTP content decoding"
        write_json(raw.with_suffix(raw.suffix + ".json"), result)
        write_json(manifest, result)
    return result
