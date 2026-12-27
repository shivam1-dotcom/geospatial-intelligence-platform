import gzip
from pathlib import Path

import pytest

from geomind.ingestion.census import (
    TABLES,
    Table,
    acs,
    geography,
    header,
    inspect_definition,
    inspect_table,
)
from geomind.io import write_json


def test_schema_and_codebook(tmp_path: Path):
    assert header("B01003") == ["GEO_ID", "B01003_E001", "B01003_M001"]
    assert "5YRData" in acs("B01003").url
    assert "TIGER2022" in geography("36061").url
    with pytest.raises(ValueError):
        acs("B01003/../")
    with pytest.raises(ValueError):
        geography("36000")
    meta = tmp_path / "dataset.json"
    e = {"label": "Estimate!!Total", "concept": "Total Population"}
    m = {"label": "Margin of Error!!Total", "concept": "Total Population"}
    write_json(meta, {"variables": {"B01003_001E": e, "B01003_001M": m}})
    assert inspect_definition(meta, group="B01003")["population"]["moe"] == "B01003_001M"
    write_json(meta, {"variables": {"B01003_001E": e}})
    with pytest.raises(ValueError):
        inspect_definition(meta, group="B01003")


def test_national_archive_rejects_early_eof_and_duplicate_ids(tmp_path: Path, monkeypatch):
    data = tmp_path / "table.gz"
    head = "|".join(header("B01003")) + "\n"
    row = "1400000US36061000100|340|5\n"
    all_rows = head + row + "1400000US36061000200|350|8\n"
    monkeypatch.setitem(TABLES, "B01003", Table(1, len(all_rows), {1: "population"}))
    monkeypatch.setattr("geomind.ingestion.census.TRACTS", 2)
    data.write_bytes(gzip.compress(all_rows.encode()))
    assert inspect_table(data, group="B01003")["nyc"] == 2
    for malformed in (row, head + row, head + row * 2, head + "1400000US36061000100|0\n"):
        data.write_bytes(gzip.compress(malformed.encode()))
        with pytest.raises(ValueError):
            inspect_table(data, group="B01003")
