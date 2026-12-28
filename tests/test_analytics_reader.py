"""Integration tests require the optional warehouse extra and a separately provisioned login."""

import os

import pytest
from pydantic import SecretStr

READER_DSN = os.getenv("GEOMIND_TEST_ANALYTICS_DSN") or os.getenv("GEOMIND_ANALYTICS_DSN")

pytestmark = [
    pytest.mark.optional,
    pytest.mark.skipif(
        os.environ.get("GEOMIND_VERIFY_WAREHOUSE") != "1" or not READER_DSN,
        reason="Isolated migrated warehouse and restricted analytics login required",
    ),
]


def test_login_defaults_grants_and_view_totals():
    from pathlib import Path

    import psycopg

    from geomind.io import read_json

    meta = read_json(Path("data/sample/nyc/snapshot.json"))
    with psycopg.connect(READER_DSN) as db:
        row = db.execute("""
            SELECT current_user,current_setting('transaction_read_only'),
                   current_setting('statement_timeout'),
                   has_schema_privilege(current_user,'geo','CREATE'),
                   has_schema_privilege(current_user,'public','CREATE')
        """).fetchone()
        assert row[:2] == ("geomind_reader", "on")
        assert row[2] in ("2500ms", "2.5s") and row[3:] == (False, False)
        accessible = db.execute("""
            SELECT relname FROM pg_catalog.pg_class c
            JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace
            WHERE n.nspname='geo' AND c.relkind IN ('r','p','v','m')
              AND has_table_privilege(current_user,c.oid,'SELECT') ORDER BY relname
        """).fetchall()
        assert accessible == [("analytics_days",), ("analytics_zones",)]
        assert db.execute("SELECT count(*) FROM geo.analytics_zones").fetchone() == (263,)
        totals = db.execute(
            """
            SELECT sum(recorded),sum(covered_bins),sum(expected_bins)
            FROM geo.analytics_days WHERE dataset_id=%s
        """,
            (meta["dataset"],),
        ).fetchone()
        expected = len(meta["zone_ids"]) * meta["bins"]
        assert totals == (meta["total"], expected - meta["missing_cells"], expected)


def test_trip_access_and_writes_denied_even_when_client_changes_default():
    import psycopg
    from psycopg.errors import InsufficientPrivilege, ReadOnlySqlTransaction

    with psycopg.connect(READER_DSN) as db:
        with pytest.raises(ReadOnlySqlTransaction):
            with db.transaction():
                db.execute("UPDATE geo.dim_zone SET name=name WHERE false")
        db.read_only = False
        for text in (
            "SELECT * FROM geo.fact_trips LIMIT 0",
            "SELECT * FROM geo.dim_zone LIMIT 0",
            "UPDATE geo.dim_zone SET name=name WHERE false",
        ):
            with pytest.raises(InsufficientPrivilege):
                with db.transaction():
                    db.execute(text)


def test_provisioning_refuses_to_replace_a_role():
    from geomind.copilot.reader import provision
    from geomind.lake.warehouse import connect, migrate

    assert migrate() == []
    with connect() as db:
        with pytest.raises(ValueError, match="high-entropy"):
            provision(db, SecretStr("too-short"))
        with pytest.raises(ValueError, match="exists"):
            provision(db, SecretStr("x" * 36))
