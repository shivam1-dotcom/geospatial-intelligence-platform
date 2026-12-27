"""Atomic local publication and stable content identifiers."""

import hashlib
import json
import os
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any


def checksum(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def fingerprint(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()[:16]


@contextmanager
def staged(path: Path) -> Iterator[Path]:
    """Keep the old result visible until a writer finishes successfully."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent, suffix=path.suffix)
    os.close(fd)
    temp = Path(name)
    try:
        yield temp
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def write_json(path: Path, data: Any) -> None:
    with staged(path) as tmp:
        tmp.write_text(
            json.dumps(data, indent=2, sort_keys=True, allow_nan=False, default=str) + "\n",
            encoding="utf-8",
            newline="\n",
        )


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def verify_bundle(root: Path, required: tuple[str, ...]) -> dict:
    """Verify a content-addressed manifest against an explicit set of expected filenames."""
    meta = read_json(root / "manifest.json")
    if meta.get("id") != fingerprint({k: v for k, v in meta.items() if k != "id"}):
        raise ValueError("Bundle manifest changed")
    if set(meta.get("files", {})) != set(required):
        raise ValueError("Unexpected bundle members")
    for name in required:
        if Path(name).name != name or checksum(root / name) != meta["files"][name]:
            raise ValueError(f"Integrity check failed for {name}")
    return meta
