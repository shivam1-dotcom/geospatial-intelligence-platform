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
@pytest.mark.skipif(
    not Path("data/manifests").is_dir(), reason="Needs complete local receipt archive"
)
def test_reproduce_entire_public_register():
    result = catalog.publish(Path("data"), BUNDLE, verify_only=True)
    assert result["count"] == 232
