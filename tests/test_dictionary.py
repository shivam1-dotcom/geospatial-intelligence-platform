"""Contract tests for the exported schema and data guide."""

import json

import pytest

from scripts.catalog import CATALOG, SCHEMA, render


def test_schema_catalog_covers_all_relationships() -> None:
    doc = json.loads(CATALOG.read_text(encoding="utf8"))
    report = render(doc)
    assert report == SCHEMA.read_text(encoding="utf8")
    relations = doc["relations"]
    assert len(relations) == 39
    assert sum(len(t["fk"]) for t in relations.values()) == 45
    assert report.count(' : "') == 45
    assert 'dim_zone |o..o{ fact_trips : "destination"' in report
    assert 'fact_zone_demand ||--o| fact_zone_arrivals : "dataset_id, zone_id, ts"' in report
    assert "geometry(MultiPolygon,4326)" in report
    assert relations["fact_zone_demand"]["kind"] == "partitioned table"


@pytest.mark.parametrize(
    ("failure", "match"),
    [("checksum", "Migrations changed"), ("table", "exactly one"), ("keys", "relationship")],
)
def test_stale_schema_is_rejected(failure: str, match: str) -> None:
    doc = json.loads(CATALOG.read_text(encoding="utf8"))
    if failure == "checksum":
        doc["migrations"].popitem()
    elif failure == "table":
        doc["relations"]["unknown"] = {}
    else:
        doc["relations"]["fact_zone_arrivals"]["fk"][0]["targets"].reverse()
    with pytest.raises(ValueError, match=match):
        render(doc)
