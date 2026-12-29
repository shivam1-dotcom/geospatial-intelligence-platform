"""Regression tests for offline receipts, failed publication and source lineage."""

import json
import shutil
from pathlib import Path

import pytest
from pydantic import ValidationError
from typer.testing import CliRunner

from geomind.cli import app
from geomind.ingestion import catalog
from geomind.io import checksum, read_json, write_json

BUNDLE = Path("data/sample/nyc")


def test_register_reconciles_held_snapshot_and_streams():
    meta = read_json(BUNDLE / "snapshot.json")
    reg = catalog.load(BUNDLE, meta)
    summary = reg.summary()
    assert summary["count"] == 232
    assert summary["scopes"] == {"file": 92, "window": 42, "gzip": 92, "stream": 6}
    assert sum(summary["categories"].values()) == summary["count"]
    assert summary["bytes"] == 4_584_072_406
    services = read_json(BUNDLE / "services/manifest.json")
    for a in reg.assets:
        if a.scope == "stream":
            assert a.sha256 == services["sources"]["fhvhv"][a.period]
            assert a.rows == services["partitions"]["fhvhv"][a.period]["source"]["schema"]["rows"]
        if a.scope == "window":
            assert a.catalog_url is not None and "?" not in a.catalog_url
        assert a.acquired_at.tzinfo is not None
        assert catalog.public_link(a.url) == a.url
    with pytest.raises(ValueError, match="another study"):
        catalog.check_inputs(reg, {**meta, "dataset": "0" * 16})
    bad = {**meta["sources"][0], "raw": 0}
    with pytest.raises(ValueError, match="inconsistent"):
        catalog.check_inputs(reg, {**meta, "sources": [bad]})


@pytest.mark.parametrize(
    "value",
    [
        "http://data.cityofnewyork.us/file",
        "https://data.cityofnewyork.us.evil.invalid/file",
        "https://u:p@www2.census.gov/file",
        "https://www2.census.gov/file?key=private",
        "https://www2.census.gov/file?%73ig=value",
        "https://127.0.0.1/",
        "file:///private",
        "https://www2.census.gov/data#token",
        "https://www2.census.gov/a\\b",
    ],
)
def test_public_register_blocks_non_public_locations(value):
    with pytest.raises(ValueError):
        catalog.public_link(value)


def test_closed_catalog_schema_and_integrity(tmp_path):
    source = read_json(BUNDLE / "register.json")
    record = source["assets"][0]
    for edit in (
        {"scope": "window", "catalog_url": None},
        {"scope": "stream", "rows": None},
        {"scope": "gzip"},
        {"name": "../file"},
        {"url": "https://www2.census.gov/?sig=a"},
        {"quality": "untested"},
        {"sha256": "a" * 63},
        {"local_path": "/private"},
    ):
        with pytest.raises(ValidationError):
            catalog.Asset.model_validate({**record, **edit})
    for invalid in ([record, record], list(reversed(source["assets"]))):
        with pytest.raises(ValueError, match="distinct"):
            catalog.Register.model_validate({**source, "assets": invalid})
    source["assets"][5]["license"] = "changed"
    write_json(tmp_path / "register.json", source)
    with pytest.raises(ValueError, match="Changed source"):
        catalog.load(tmp_path, read_json(BUNDLE / "snapshot.json"))


def test_minimal_cli_publish_then_reject_unverified_bytes(tmp_path, monkeypatch):
    home = tmp_path / "lake"
    snapshot = tmp_path / "bundle"
    sample = read_json(BUNDLE / "register.json")
    asset = next(a for a in sample["assets"] if a["name"] == "yellow_tripdata_2024-01.parquet")
    # The fixture bytes test the receipt path only, not a raw Parquet parser.
    path = tmp_path / "test-source"
    path.write_bytes(b"isolated small fixture")
    source = {
        **{
            k: v
            for k, v in asset.items()
            if k not in ("fields", "category", "rows", "title", "scope", "catalog_url")
        },
        "schema": {"rows": 10, "fields": ["PULocationID"]},
        "bytes": path.stat().st_size,
        "sha256": checksum(path),
    }
    raw = home / "bronze" / source["sha256"] / source["name"]
    raw.parent.mkdir(parents=True)
    shutil.copyfile(path, raw)
    item = home / "manifests" / (raw.name + ".json")
    write_json(item, source)
    write_json(raw.with_name(raw.name + ".json"), source)
    meta = {
        "dataset": "3" * 16,
        "sources": [{"month": "2024-01", "raw": 10, "input": source["sha256"]}],
    }
    write_json(snapshot / "snapshot.json", meta)
    monkeypatch.setenv("GEOMIND_HOME", str(home))
    cli = CliRunner()
    cmd = ["data", "register", "--bundle", str(snapshot)]
    made = cli.invoke(app, cmd)
    assert made.exit_code == 0, made.exception
    assert json.loads(made.output)["count"] == 1
    assert cli.invoke(app, [*cmd, "--verify-only"]).exit_code == 0
    records = catalog.verified_receipts(home)
    assert records == [source]
    assert catalog.from_receipts(records, snapshot, meta) == catalog.load(snapshot, meta)
    with pytest.raises(ValueError, match="Duplicate source receipt"):
        catalog.from_receipts(records * 2, snapshot, meta)
    saved = snapshot / "register.json"
    old = checksum(saved)
    write_json(item, {**source, "license": "changed"})
    with pytest.raises(ValueError, match="bronze copy"):
        catalog.publish(home, snapshot)
    write_json(item, source)
    raw.write_bytes(b"overwritten source")
    with pytest.raises(ValueError, match="Integrity"):
        catalog.publish(home, snapshot)
    assert checksum(saved) == old


@pytest.mark.real
def test_reproduce_entire_public_register(verification_inputs):
    home = Path("data")
    if verification_inputs is None:
        if not (home / "manifests").is_dir():
            pytest.skip("Needs complete local receipt archive")
        result = catalog.publish(home, BUNDLE, verify_only=True)
        assert result["count"] == 232
        return

    # Hosted verification rebuilds every index entry, including the six service
    # streams, and re-hashes all 29 actual sources in this smaller checkout.
    records = read_json(verification_inputs / "receipts.json")
    index = {record["name"]: record for record in records}
    assert len(records) == len(index) == 226
    present = catalog.verified_receipts(home) + catalog.verified_receipts(
        verification_inputs / "january"
    )
    assert len(present) == len({r["name"] for r in present}) == 29
    for record in present:
        assert record == index[record["name"]]
    meta = read_json(BUNDLE / "snapshot.json")
    rebuilt = catalog.from_receipts(records, BUNDLE, meta)
    assert rebuilt == catalog.load(BUNDLE, meta)
    assert rebuilt.summary()["count"] == 232
