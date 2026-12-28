"""Independent reference computations for bounded SQL and the two spatial backends."""

import os
from dataclasses import replace
from datetime import date
from pathlib import Path

import numpy as np
import pytest
from pydantic import SecretStr, ValidationError

from backend.snapshot import Snapshot
from geomind.copilot.database import Catalog, Unavailable, aggregate_days, local, postgres
from geomind.copilot.queries import Question, compile_query, validate
from geomind.geospatial.operations import distance_m


@pytest.fixture(scope="module")
def source():
    return Snapshot(Path("data/sample/nyc"))


@pytest.fixture(scope="module")
def catalog(source):
    return Catalog(source)


def query(source, group="total", **changes):
    spec = dict(group=group, dataset=source.meta["dataset"], zones=source.ids)
    if group in ("nearby", "contains"):
        spec["point"] = (-73.985, 40.758)
    else:
        spec.update(start=date(2024, 1, 1), stop=date(2024, 7, 1))
    return Question.model_validate(spec | changes)


def test_ungrouped_and_daylight_saving_counts(source, catalog):
    total = catalog.run(query(source)).rows[0]
    assert total == dict(
        days=182,
        locations=263,
        pickups=int(source.pickups.sum(dtype=np.int64)),
        observed=source.pickups.size,
        expected=source.pickups.size,
    )
    daily = catalog.run(query(source, "days", limit=200))
    assert daily.evidence()["template"] == daily.statement.signature
    assert len(daily.rows) == 182 and sum(r["pickups"] for r in daily.rows) == total["pickups"]
    for row in daily.rows:
        d = row["local_day"]
        assert row["pickups"] == source.meta["profiles"]["day"][d]["total"]
        assert row["observed"] == (92 if d == "2024-03-10" else 96) * len(source.ids)


def test_comparison_and_order_use_matching_areas(source, catalog):
    pairs = ("Brooklyn", "Queens")
    selection = tuple(z["zone_id"] for z in source.zones if z["borough"] in pairs)
    rows = catalog.run(query(source, "boroughs", zones=selection)).rows
    assert {r["borough"] for r in rows} == set(pairs)
    for row in rows:
        k = [i for i, z in enumerate(source.zones) if z["borough"] == row["borough"]]
        assert row["pickups"] == source.pickups[:, k].sum(dtype=np.float64)
    periods = catalog.run(query(source, "weekparts")).rows
    for r in periods:
        assert r["pickups"] == source.meta["profiles"]["weekend"][str(r["is_weekend"])]["total"]
    june = catalog.run(query(source, "zones", limit=7, start="2024-06-01")).rows
    counts = source.pickups[source.meta["test_start"] :].sum(0)
    expected = np.argsort(-counts, kind="stable")[:7]
    assert [r["zone_id"] for r in june] == [source.ids[i] for i in expected]
    assert [r["pickups"] for r in june] == counts[expected].tolist()


def test_unknown_reading_is_excluded_from_counts_and_invalidates_total(source):
    from copy import copy

    broken = copy(source)
    broken.pickups = source.pickups.copy()
    broken.pickups[0, 0] = np.nan
    answer = Catalog(broken).run(query(broken, zones=[1])).rows[0]
    assert answer["pickups"] is None and answer["observed"] == answer["expected"] - 1
    broken.pickups = broken.pickups[:-1]
    with pytest.raises(ValueError, match="calendar"):
        aggregate_days(broken)


def test_true_geodesic_anchors_and_full_coverage(source, catalog):
    pt = (-73.985, 40.758)
    within = catalog.run(query(source, "contains", point=pt))
    assert [v["zone_id"] for v in within.rows] == [230]
    d = sorted(
        (distance_m(pt, tuple(a)), i) for i, a in zip(source.ids, source.anchors, strict=True)
    )
    nearby = catalog.run(query(source, "nearby", radius_m=2000, limit=100)).rows
    assert [v["zone_id"] for v in nearby] == [i for r, i in d if r <= 2000]
    assert not catalog.run(query(source, "nearby", radius_m=1)).rows
    assert not catalog.run(query(source, "contains", point=(-74.4, 40.2))).rows
    assert not catalog.run(query(source, "contains", zones=[1, 2, 3])).rows


@pytest.mark.parametrize(
    "bad",
    [
        {"group": "anything"},
        {"zones": []},
        {"zones": [1, 1]},
        {"zones": [0]},
        {"zones": [True]},
        {"limit": 301},
        {"limit": 0},
        {"limit": True},
        {"sql": "SELECT 1"},
        {"start": "2024-07-01"},
        {"dataset": "x"},
        {"radius_m": 5},
        {"point": (-74, 41)},
    ],
)
def test_only_supported_bound_arguments(source, bad):
    with pytest.raises(ValidationError):
        query(source, **bad)


def test_outside_data_and_coordinate_validation(source, catalog):
    for key in (
        dict(point=(40, -74)),
        dict(radius_m=-1),
        dict(point=(-74, np.nan)),
        dict(stop="2024-06-01"),
    ):
        with pytest.raises(ValidationError):
            query(source, "nearby", **key)
    with pytest.raises(ValidationError):
        query(source, "contains", radius_m=15)
    for bad in ({"dataset": "f" * 16}, {"start": "2023-12-31"}, {"stop": "2024-07-02"}):
        with pytest.raises(ValueError):
            catalog.run(query(source, **bad))


@pytest.mark.parametrize("engine", ["duckdb", "postgis"])
def test_tamper_detection_before_any_connection(source, engine):
    q = query(source, "zones", limit=4)
    approved = compile_query(q, engine)
    assert validate(q, engine, approved) == approved
    assert q.dataset not in approved.text
    for changed in (
        replace(approved, text=approved.text + "; SELECT 2"),
        replace(approved, text=approved.text.replace("analytics_days", "fact_zone_demand")),
        replace(approved, text=approved.text.replace("SELECT", "DELETE")),
        replace(approved, parameters=(*approved.parameters[:-1], 99)),
        replace(approved, text="SELECT 1"),
    ):
        with pytest.raises(ValueError, match="exact approved"):
            if engine == "duckdb":
                local(q, changed, {})
            else:
                postgres(q, changed, SecretStr(""))
    with pytest.raises(ValueError):
        compile_query(q.model_copy(update={"limit": 301}), engine)


@pytest.mark.optional
def test_never_fall_back_to_privileged_login_or_expose_a_connection_string(source):
    pytest.importorskip("psycopg")
    for config in (
        "user=postgres password=secretFixtureValue",
        "invalidCredentials=secretFixtureValue",
    ):
        with pytest.raises(Unavailable) as error:
            Catalog(source, SecretStr(config)).run(query(source))
        assert "secretFixtureValue" not in str(error.value)


READER_DSN = os.getenv("GEOMIND_TEST_ANALYTICS_DSN") or os.getenv("GEOMIND_ANALYTICS_DSN")


@pytest.mark.optional
@pytest.mark.skipif(
    os.getenv("GEOMIND_VERIFY_WAREHOUSE") != "1" or not READER_DSN,
    reason="Requires separately provisioned analytics views and reader",
)
def test_equivalent_postgis_and_offline_execution(source, catalog):
    pg = Catalog(source, SecretStr(READER_DSN))
    questions = [
        query(source, op, limit=300) for op in ("total", "zones", "boroughs", "days", "weekparts")
    ]
    questions.extend(
        [
            query(source, "weekparts", zones=[1, 230], start="2024-03-09", stop="2024-03-13"),
            query(source, "zones", limit=5, zones=[13, 45, 48, 137, 162, 230]),
        ]
    )
    for q in questions:
        assert pg.run(q).rows == catalog.run(q).rows
    for pt in ((-73.985, 40.758), (-73.79, 40.645), (-74.022, 40.752), tuple(source.anchors[50])):
        for kind, radius in (("contains", None), ("nearby", None), ("nearby", 5000.0)):
            q = query(source, kind, point=pt, radius_m=radius, limit=50)
            server = pg.run(q).rows
            client = catalog.run(q).rows
            assert [r["zone_id"] for r in server] == [r["zone_id"] for r in client]
            np.testing.assert_allclose(
                [r["distance_m"] for r in server],
                [r["distance_m"] for r in client],
                atol=1e-5,
                rtol=0,
            )
