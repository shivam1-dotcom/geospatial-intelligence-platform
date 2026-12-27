"""Independent no-write checks of column interpretation and daily reconciliation."""

import json
import os
from datetime import date
from pathlib import Path

import pytest

pytest.importorskip("alembic")
pytest.importorskip("geoalchemy2")
from geomind.lake import audit


def catalog():
    return json.loads(audit.CATALOG.read_text("utf8"))


def test_declared_postgis_contract():
    model = audit.model(catalog())
    assert len(model.tables) == 34
    assert sum(len(t.columns) for t in model.tables.values()) == 166
    assert sum(len(t.foreign_key_constraints) for t in model.tables.values()) == 45
    zone = model.tables["geo.dim_zone"]
    assert (zone.c.shape.type.srid, zone.c.shape.type.geometry_type) == (4326, "MULTIPOLYGON")
    assert zone.c.anchor.type.geometry_type == "POINT"
    demand = model.tables["geo.fact_zone_demand"]
    assert list(demand.primary_key.columns.keys()) == ["dataset_id", "zone_id", "ts"]
    assert demand.c.ts.type.timezone and demand.c.pickups.nullable
    assert not demand.c.observed.nullable
    records = catalog()
    records["relations"]["dim_date"]["columns"][0]["type"] = "unknown"
    with pytest.raises(ValueError, match="Unsupported physical"):
        audit.model(records)


def test_distinguish_missing_and_observed_zero_and_partial_days():
    d = date(2024, 3, 10)
    values = [(1, d, True, None, 0, 92), (2, d, True, 0, 92, 92), (3, d, True, 4, 91, 92)]
    assert audit.reconcile("release", values, iter(values)) == {
        "dataset": "release",
        "days": 1,
        "zones": 3,
        "zone_days": 3,
        "pickups": 4,
        "missing_bins": 93,
    }
    with pytest.raises(ValueError, match="zone 1"):
        audit.reconcile("release", values, [(1, d, True, 0, 0, 92), *values[1:]])
    with pytest.raises(ValueError, match="zone 2"):
        audit.reconcile(
            "release", values, [values[0], (2, d, True, 4, 92, 92), (3, d, True, 0, 91, 92)]
        )
    for bad in [values[:2], [*values, values[0]]]:
        with pytest.raises(ValueError, match="zip"):
            audit.reconcile("release", values, bad)
    with pytest.raises(ValueError, match="No expected"):
        audit.reconcile("release", [], [])


def test_changed_local_panel(tmp_path: Path):
    (tmp_path / "panel.parquet").write_bytes(b"changed file")
    (tmp_path / "manifest.json").write_text('{"files":{"panel.parquet":"wrong"}}')
    with pytest.raises(ValueError, match="gold manifest"):
        audit.panel(tmp_path)


physical = pytest.mark.skipif(
    os.getenv("GEOMIND_VERIFY_WAREHOUSE") != "1",
    reason="Requires isolated PostGIS, both datasets and reader",
)


@pytest.mark.optional
@physical
def test_read_only_audit_matches_receipt():
    live = audit.audit(Path("data/sample/nyc"), Path("data/gold/dev"), check_reader=True)
    receipt = json.loads(Path("reports/schema-audit.json").read_text("utf8"))
    assert live.pop("versions").keys() == receipt.pop("versions").keys()
    assert live == receipt


@pytest.mark.optional
@physical
def test_schema_comparison_catches_changes_without_ddl():
    import sqlalchemy as sa

    engine = sa.create_engine(
        "postgresql+psycopg://", creator=audit.connect, poolclass=sa.pool.NullPool
    )
    with engine.connect() as db:
        db.execute(sa.text("SET TRANSACTION READ ONLY"))
        doc = catalog()
        doc["relations"]["fact_zone_arrivals"]["fk"].clear()
        with pytest.raises(ValueError, match="Alembic"):
            audit.compare(db, audit.model(doc))
        doc = catalog()
        doc["relations"]["dim_zone"]["columns"][2]["type"] = "integer"
        with pytest.raises(ValueError, match="Alembic"):
            audit.compare(db, audit.model(doc))
        assert db.scalar(sa.text("SHOW transaction_read_only")) == "on"
