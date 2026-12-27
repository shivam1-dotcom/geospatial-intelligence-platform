"""Create a Compose PostGIS backup or verify one in a new, empty database."""

import argparse
import hashlib
import json
import os
import re
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

COMMAND = ("docker", "compose", "exec", "-T", "warehouse")
SOURCE = "geomind"
QUERIES = {
    "days": (
        "SELECT dataset_id,zone_id,local_day,is_weekend,recorded,covered_bins,expected_bins"
        ' FROM geo.analytics_days ORDER BY dataset_id COLLATE "C",zone_id,local_day'
    ),
    "zones": (
        "SELECT zone_id,name,borough,ST_AsEWKB(anchor,'XDR'),ST_AsEWKB(shape,'XDR')"
        " FROM geo.analytics_zones ORDER BY zone_id"
    ),
}


def check_output(path: Path) -> str:
    with path.open("rb") as data:
        if data.read(5) != b"PGDMP":
            raise ValueError("Not a PostgreSQL custom archive")
        data.seek(0)
        return hashlib.file_digest(data, "sha256").hexdigest()


def analytics(db: str) -> dict:
    """Stream stable, ordered, public view rows through a checksum without saving raw exports."""
    result = {}
    for key, query in QUERIES.items():
        sql = f"SET ROLE geomind_reader; SET DateStyle TO ISO; COPY ({query}) TO STDOUT"
        args = [*COMMAND, "psql", "-Xq", "-v", "ON_ERROR_STOP=1", "-U", SOURCE, "-d", db, "-c", sql]
        digest = hashlib.sha256()
        rows = 0
        with subprocess.Popen(args, stdout=subprocess.PIPE) as process:
            stream = process.stdout
            if stream is None:
                raise RuntimeError("No database output")
            while chunk := stream.read(512 * 1024):
                rows += chunk.count(b"\n")
                digest.update(chunk)
            if process.wait() or not rows:
                raise RuntimeError(f"Expected a nonempty {key} view")
        result[key] = {"sha256": digest.hexdigest(), "rows": rows}
    return result


def backup(destination: Path) -> dict:
    """Use a fresh directory. Only completed backups have a manifest."""
    started = time.monotonic()
    destination.mkdir(mode=0o700, parents=True, exist_ok=False)
    file = destination / "warehouse.dump"
    expected = analytics(SOURCE)
    with file.open("xb") as stream:
        subprocess.run(
            [*COMMAND, "pg_dump", "-U", SOURCE, "-Fc", "-d", SOURCE], check=True, stdout=stream
        )
    digest = check_output(file)
    if analytics(SOURCE) != expected:
        raise RuntimeError("Reader views changed. Pause writers and create a new backup.")
    record = dict(
        format="geomind-pgdump-v1",
        completed_utc=datetime.now(UTC).isoformat(),
        seconds=round(time.monotonic() - started, 3),
        analytics=expected,
        bytes=file.stat().st_size,
        sha256=digest,
    )
    with (destination / "manifest.json").open("x", encoding="utf-8", newline="\n") as out:
        print(json.dumps(record, indent=2, sort_keys=True), file=out)
    return record


def restore(destination: Path, database: str) -> dict:
    if not re.fullmatch("geomind_verify_[a-z0-9]{6,32}", database):
        raise ValueError(
            "Choose a new geomind_verify_ name with 6 to 32 lowercase letters or digits"
        )
    file = destination / "warehouse.dump"
    record = json.loads((destination / "manifest.json").read_text(encoding="utf-8"))
    if (
        record.get("format") != "geomind-pgdump-v1"
        or check_output(file) != record.get("sha256")
        or file.stat().st_size != record.get("bytes")
        or set(record.get("analytics", {})) != set(QUERIES)
    ):
        raise ValueError("Invalid backup manifest or archive digest")
    started = time.monotonic()
    subprocess.run([*COMMAND, "createdb", "-U", SOURCE, "-T", "template0", database], check=True)
    with file.open("rb") as data:
        subprocess.run(
            [
                *COMMAND,
                "pg_restore",
                "--exit-on-error",
                "--single-transaction",
                "-U",
                SOURCE,
                "-d",
                database,
            ],
            stdin=data,
            check=True,
        )
    actual = analytics(database)
    if actual != record["analytics"]:
        raise RuntimeError(f"Restored data mismatch. Inspect {database} before using it.")
    return dict(
        database=database,
        verified_utc=datetime.now(UTC).isoformat(),
        seconds=round(time.monotonic() - started, 3),
        analytics=actual,
        sha256=record["sha256"],
    )


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    operations = parser.add_subparsers(dest="action", required=True)
    operations.add_parser("backup").add_argument("directory", type=Path)
    test = operations.add_parser("verify")
    test.add_argument("directory", type=Path)
    test.add_argument("--database", default="geomind_verify_" + uuid4().hex[:12])
    args = parser.parse_args()
    if args.action == "backup":
        result = backup(args.directory)
    else:
        result = restore(args.directory, args.database)
    print(json.dumps(result, indent=2, sort_keys=True))
