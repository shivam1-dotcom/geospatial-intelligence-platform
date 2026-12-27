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
