"""Prepare the real verification inputs in a fresh checkout, without an external account."""

from __future__ import annotations

import argparse
import shutil
import time
from pathlib import Path

import httpx

from geomind.config import Settings
from geomind.ingestion import catalog, tlc
from geomind.ingestion.registry import Source, resolve
from geomind.io import checksum, read_json, staged, write_json
from geomind.lake.gold import process
from scripts.ci_forecast import restore_model
from scripts.ci_study import BUNDLE, STUDY, pack, receipts, unpack

HOME = Path("data")
SCRATCH = Path("runs/verification")
MONTH = "2024-01"


def fresh(home: Path, scratch: Path) -> None:
    """Never merge CI state into a developer's working study."""
    if home.is_symlink() or scratch.parent.is_symlink() or scratch.is_symlink() or scratch.exists():
        raise FileExistsError("Use a fresh worktree without a previous verification run")
    if any(p.name != "sample" and p.name != ".gitkeep" for p in home.iterdir()):
        raise FileExistsError("Use a fresh worktree with only the tracked data/sample release")


def download(source: Source, record: dict, destination: Path) -> None:
    """Limit each request to the URL in the connector and the size in the audited receipt."""
    for attempt in range(4):
        try:
            with staged(destination) as tmp:
                with httpx.stream("GET", source.url, timeout=90.0) as response:
                    response.raise_for_status()
                    with tmp.open("wb") as out:
                        for chunk in response.iter_bytes(chunk_size=256 * 1024):
                            if out.tell() + len(chunk) > record["bytes"]:
                                raise ValueError(f"{source.name} is larger than the audited source")
                            out.write(chunk)
                if tmp.stat().st_size != record["bytes"] or checksum(tmp) != record["sha256"]:
                    raise ValueError(f"{source.name} differs from the audited source")
            return
        except httpx.HTTPError as error:
            if attempt == 3:
                raise
            print(
                f"TLC request failed ({type(error).__name__}), retrying {source.name}", flush=True
            )
            time.sleep(2 ** (attempt + 1))


def january(home: Path, root: Path, lookup: dict[str, dict], local: Path | None):
    for source in (tlc.ZONES, tlc.LOOKUP, tlc.trip_source(MONTH)):
        record = lookup[source.name]
        if record["url"] != source.url or record["schema_version"] != source.schema_version:
            raise ValueError("TLC specification has changed")
        path = root / "bronze" / record["sha256"] / source.name
        path.parent.mkdir(parents=True, exist_ok=True)
        if local is None:
            download(source, record, path)
        else:
            shutil.copyfile(resolve(local, source), path)
        receipts(root, record, path)
        print(f"Verified {source.name} ({record['bytes']:,} bytes)", flush=True)
    # Parquet pages can differ by writer and CPU. Use a separate, self-consistent
    # development study for the route test, retaining the original warehouse hashes.
    actual = process(Settings(home=root, profile="dev"))
    expected = read_json(home / "gold/dev/manifest.json")
    for key in ("bins", "cells", "pickups", "missing_cells", "zone_ids", "zero_cells"):
        if actual[key] != expected[key]:
            raise ValueError(f"January study mismatch for {key}")
    clean = actual["partitions"][0]
    for key, value in expected["partitions"][0].items():
        if key not in {"seconds", "sha256", "quarantine_sha256"} and clean[key] != value:
            raise ValueError(f"TLC reconciliation failed for {key}")
    return clean


def restore(local: Path | None) -> dict:
    fresh(HOME, SCRATCH)
    lookup = unpack(HOME, SCRATCH)
    run = restore_model(HOME, BUNDLE)
    print("Verified published forecast artifacts", run, flush=True)
    clean = january(HOME, SCRATCH / "january", lookup, local)
    data = catalog.verified_receipts(HOME) + catalog.verified_receipts(SCRATCH / "january")
    if len(data) != 29 or any(row != lookup[row["name"]] for row in data):
        raise ValueError("The materialized public inputs changed")
    return {
        "archive_sha256": checksum(STUDY),
        "model_run": run,
        "model_files": len(read_json(Path("reports/forecast-run.json"))["artifacts"]),
        "register_entries": len(catalog.load(BUNDLE, read_json(BUNDLE / "snapshot.json")).assets),
        "archived_file_receipts": len(lookup),
        "source_files_rehashed": len(data),
        "source_bytes_rehashed": sum(row["bytes"] for row in data),
        "january": clean,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("pack", help="Rebuild the fixture from all verified local source files")
    load = commands.add_parser("restore", help="Rebuild the test study in a clean checkout")
    load.add_argument(
        "--local", type=Path, help="Use a verified data home instead of downloading TLC"
    )
    opts = parser.parse_args()
    if opts.action == "pack":
        pack(HOME)
    else:
        details = restore(opts.local)
        write_json(Path("runs/ci/study.json"), details)
        print("Rebuilt the register and reconciled January", details)


if __name__ == "__main__":
    main()
