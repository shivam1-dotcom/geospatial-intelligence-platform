"""Offline source contracts for city data. Test records exercise ingestion only."""

from pathlib import Path

import httpx
import pytest

from geomind.config import Settings
from geomind.ingestion import civic
from geomind.ingestion.registry import resolve
from geomind.io import read_json, write_json


def wire(change="", n=1):
    hits = []

    def handle(req):
        key = str(req.url)
        hits.append(key)
        for spec in civic.ASSETS:
            if key == spec.catalog.url:
                return httpx.Response(
                    200,
                    json={
                        "id": spec.code,
                        "name": spec.key,
                        "provenance": "official",
                        "rowsUpdatedAt": 1710400000
                        + int(change == "revision" and hits.count(key) > 1),
                        "columns": [
                            {
                                "fieldName": field,
                                "dataTypeName": "wrong" if change == "fields" else dtype,
                            }
                            for field, dtype in spec.fields.items()
                        ],
                    },
                )
            if key == spec.control().url:
                return httpx.Response(
                    200, json=[{"m": str(i + 1), "n": str(n)} for i, _ in enumerate(spec.periods)]
                )
            for m in spec.periods:
                if key == spec.rows(m).url:
                    row = ",".join(["unit"] * len(spec.fields))
                    return httpx.Response(
                        200, content=(",".join(spec.fields) + "\n" + row + "\n").encode()
                    )
        pytest.fail("Unexpected URL " + key)

    return httpx.Client(transport=httpx.MockTransport(handle)), hits


def test_download_and_verified_offline_rebuild(tmp_path, monkeypatch):
    client, hits = wire()
    cfg = Settings(home=tmp_path)
    monkeypatch.setattr(civic.nyc, "connection", lambda: client)
    r = civic.download(cfg)
    assert len(hits) == 30
    assert [r["assets"][s.key]["total"] for s in civic.ASSETS] == [6, 6, 1, 1, 1]
    assert civic.download(cfg) == r
    assert len(hits) == 30
    path = tmp_path / "civic" / civic.RECEIPT
    write_json(path, {**r, "id": "changed"})
    with pytest.raises(ValueError, match="manifest"):
        civic.verified_inputs(tmp_path)
    write_json(path, r)
    raw = resolve(tmp_path, civic.METERS.rows("inventory"))
    raw.write_bytes(b"damaged")
    with pytest.raises(ValueError, match="Integrity"):
        civic.verified_inputs(tmp_path)


@pytest.mark.parametrize(
    ("change", "count", "message"),
    [
        ("revision", 1, "NYC source changed"),
        ("fields", 1, "catalog column mismatch"),
        ("", 2, "Source and control"),
        ("", 100000, "excessive"),
    ],
)
def test_no_receipt_on_partial_results(tmp_path, monkeypatch, change, count, message):
    client, _ = wire(change, count)
    monkeypatch.setattr(civic.nyc, "connection", lambda: client)
    with pytest.raises(ValueError, match=message):
        civic.download(Settings(home=tmp_path))
    assert not (tmp_path / "civic" / civic.RECEIPT).exists()


def test_months_and_published_projections(tmp_path):
    reference = read_json(Path("reports/civic-preflight.json"))["assets"]
    for s in civic.ASSETS:
        ref = reference[s.key]
        assert s.code == ref["id"] and s.refresh == ref["update"]
        assert ref["projection"] == list(s.fields)
        assert all(ref["fields"][k] == v for k, v in s.fields.items())
        with pytest.raises(ValueError):
            s.rows("2023-05")
        with pytest.raises(ValueError):
            s.window("2025-01")
        f = tmp_path / "check.json"
        write_json(f, [])
        with pytest.raises(ValueError, match="number"):
            s.verify_control(f)
    write_json(f, [{"n": 1, "m": 1}] * 6)
    with pytest.raises(ValueError, match="repeated month"):
        civic.PERMITS.verify_control(f)
    assert "2024-07-01T00:00:00" in civic.CRASHES.window("2024-06")
    assert "2024-02-01" in civic.PERMITS.window("2024-01")
    assert "inventory" in civic.METERS.rows("inventory").name
