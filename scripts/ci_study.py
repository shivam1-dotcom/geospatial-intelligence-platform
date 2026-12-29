"""Build and read the small, fixed set of historical inputs used for CI.

Packing requires the complete source archive. Restoring works from a clean Git
checkout and never extracts arbitrary ZIP member names into the working tree.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from geomind.ingestion import catalog, civic, weather
from geomind.io import checksum, read_json, staged, write_json
from geomind.satellite import zonal

BUNDLE = Path("data/sample/nyc")
FIXTURE = Path("tests/fixtures/verification")
STUDY = FIXTURE / "study.zip"
INDEX = FIXTURE / "index.json"
MAX_SIZE = 40 * 1024 * 1024
PROFILES = ("dev", "full")


def study_files() -> tuple[str, ...]:
    tables = ("flows", "hourly", "panel", "train_flows", "trip_stats")
    return (
        "silver/zones.parquet",
        "civic/sources.json",
        *(f"gold/{p}/manifest.json" for p in PROFILES),
        *(f"gold/{p}/{t}.parquet" for p in PROFILES for t in tables),
        *(f"graphs/{p}/{f}" for p in PROFILES for f in ("graph.json", "relations.npz")),
    )


def public_sources():
    yield weather.SOURCE
    for spec in civic.ASSETS:
        yield spec.catalog
        yield spec.control()
        for month in spec.periods:
            yield spec.rows(month)


def audit(records: list[dict]) -> dict[str, dict]:
    meta = read_json(BUNDLE / "snapshot.json")
    register = catalog.from_receipts(records, BUNDLE, meta)
    if register != catalog.load(BUNDLE, meta) or len(records) != 226:
        raise ValueError("The source receipts do not reproduce the public register")
    return {item["name"]: item for item in records}


def paths(home: Path, scratch: Path, records: dict[str, dict]) -> dict[str, Path]:
    files = {name: home / name for name in study_files()}
    files["receipts.json"] = scratch / "receipts.json"
    for name in (*zonal.native_files(), "manifest.json"):
        files["native/" + name] = scratch / "native" / name
    for source in public_sources():
        record = records[source.name]
        if record["url"] != source.url or record["schema_version"] != source.schema_version:
            raise ValueError("Public query has changed")
        files["public/" + source.name] = home / "bronze" / record["sha256"] / source.name
    return files


def pack(home: Path):
    """Verify originals before selecting public projections, derived products and receipts."""
    records = catalog.verified_receipts(home)
    lookup = audit(records)
    civic.verified_inputs(home)
    with tempfile.TemporaryDirectory() as tmp:
        scratch = Path(tmp)
        write_json(scratch / "receipts.json", records)
        zonal.export_native(home, scratch / "native")
        files = paths(home, scratch, lookup)
        with staged(STUDY) as temp, ZipFile(temp, "w") as target:
            for name, src in sorted(files.items()):
                info = ZipInfo(name)
                info.compress_type = ZIP_DEFLATED
                info.create_system = 3
                target.writestr(info, src.read_bytes())
        write_json(
            INDEX,
            {
                "dataset": read_json(BUNDLE / "snapshot.json")["dataset"],
                "sha256": checksum(STUDY),
                "files": {k: checksum(v) for k, v in files.items()},
            },
        )
    print("Verified", len(records), "original files and packaged", len(files), "members")


def check_members(archive: ZipFile, allowed: set[str]) -> None:
    members = archive.infolist()
    if (
        len(members) != len(allowed)
        or set(archive.namelist()) != allowed
        or sum(item.file_size for item in members) > MAX_SIZE
    ):
        raise ValueError("Unexpected or oversized study archive")


def receipts(home: Path, record: dict, target: Path):
    if checksum(target) != record["sha256"] or target.stat().st_size != record["bytes"]:
        raise ValueError(f"Invalid public input {target.name}")
    write_json(home / "manifests" / (target.name + ".json"), record)
    write_json(target.with_name(target.name + ".json"), record)


def unpack(home: Path, scratch: Path) -> dict[str, dict]:
    index = read_json(INDEX)
    if (
        checksum(STUDY) != index["sha256"]
        or index["dataset"] != read_json(BUNDLE / "snapshot.json")["dataset"]
    ):
        raise ValueError("Unverified study archive or mismatched dataset")
    with ZipFile(STUDY) as archive:
        check_members(archive, set(index["files"]))
        lookup = audit(json.loads(archive.read("receipts.json")))
        targets = paths(home, scratch, lookup)
        check_members(archive, set(targets))
        for name, target in targets.items():
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as out:
                out.write(archive.read(name))
            if checksum(target) != index["files"][name]:
                raise ValueError(f"Study member failed verification: {name}")
            if name.startswith("public/"):
                receipts(home, lookup[target.name], target)
    civic.verified_inputs(home)
    for profile in PROFILES:
        gold = home / "gold" / profile
        manifest = read_json(gold / "manifest.json")
        for path in gold.glob("*.parquet"):
            if checksum(path) != manifest["files"][path.name]:
                raise ValueError("Invalid gold table")
        if checksum(home / "silver/zones.parquet") != manifest["zone_file"]:
            raise ValueError("Zone file differs from original study")
    return lookup
