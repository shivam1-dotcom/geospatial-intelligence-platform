"""Run against both a fresh PostGIS database and a warehouse with loaded facts."""

import os
from pathlib import Path

import pytest

pytestmark = [
    pytest.mark.optional,
    pytest.mark.skipif(
        os.getenv("GEOMIND_VERIFY_WAREHOUSE") != "1",
        reason="Requires a scratch PostGIS database",
    ),
]


def test_snapshot_seed_is_idempotent_and_does_not_add_fake_quarters():
    from geomind.io import read_json
    from geomind.lake.release import seed
    from geomind.lake.warehouse import connect, migrate

    bundle = Path("data/sample/nyc")
    s = read_json(bundle / "snapshot.json")
    migrate()
    assert not migrate()
    with connect() as db:
        loaded = db.execute("SELECT * FROM geo.dataset ORDER BY dataset_id").fetchall()
    first = seed(bundle)
    assert seed(bundle) == dict(first, loaded=False)
    assert first["dataset"] == s["dataset"] and first["pickups"] == s["total"]
    assert first["zone_days"] == 182 * len(s["zone_ids"])
    with connect() as db:
        assert loaded == db.execute("SELECT * FROM geo.dataset ORDER BY dataset_id").fetchall()
        assert db.execute(
            """SELECT count(*),sum(recorded),sum(covered_bins),sum(expected_bins),
            count(*) FILTER (WHERE expected_bins=92)
            FROM geo.analytics_days WHERE dataset_id=%s""",
            (s["dataset"],),
        ).fetchone() == (
            first["zone_days"],
            s["total"],
            s["bins"] * first["zones"] - s["missing_cells"],
            s["bins"] * first["zones"],
            first["zones"],
        )
        assert db.execute("""SELECT zone_id FROM geo.analytics_zones WHERE
            ST_Covers(shape,ST_SetSRID(ST_Point(-73.985,40.758),4326))""").fetchall() == [(230,)]
