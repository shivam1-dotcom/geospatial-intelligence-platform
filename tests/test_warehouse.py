import os

import pytest

from geomind.config import Settings


@pytest.mark.optional
@pytest.mark.skipif(
    os.getenv("GEOMIND_VERIFY_WAREHOUSE") != "1",
    reason="Requires isolated test PostGIS and processed dev panel",
)
def test_warehouse() -> None:
    from geomind.lake.warehouse import connect, load, migrate

    migrate()
    assert migrate() == []
    cfg = Settings(profile="dev")
    assert load(cfg) == load(cfg)
    with connect() as db:
        assert db.execute(
            "SELECT count(*) FROM geo.dim_zone WHERE ST_IsValid(shape)"
        ).fetchone() == (263,)
        assert db.execute(
            "SELECT zone_id FROM geo.dim_zone WHERE ST_Covers(shape,ST_SetSRID(ST_Point(-73.985,40.758),4326))"
        ).fetchone() == (230,)
        assert db.execute(
            "SELECT count(*) FROM geo.daily_zone WHERE covered_bins<>expected_bins"
        ).fetchone() == (0,)


@pytest.mark.optional
@pytest.mark.skipif(
    os.getenv("GEOMIND_VERIFY_WAREHOUSE") != "1", reason="Requires migrated PostGIS"
)
def test_physical_data_dictionary() -> None:
    import json

    from scripts.catalog import CATALOG, extract

    assert extract() == json.loads(CATALOG.read_text(encoding="utf8"))
