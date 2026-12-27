"""Separate gauge-year benchmark and nominal forecast-vintage contract."""

import json
from urllib.parse import parse_qs, urlsplit

import numpy as np
import pytest

from geomind.environment.outlook import predictors, strata, study
from geomind.environment.outlook_data import (
    DAYS,
    METRIC,
    MODELS,
    SITES,
    UTC,
    archive,
    parse,
    totals,
)


def points():
    return {k: {"point": [-73.95, 40.8]} for k in SITES}


def test_previous_day_archive_schema_order_and_units(tmp_path):
    request = archive(MODELS[1], points())
    assert parse_qs(urlsplit(request.url).query)["hourly"] == ["precipitation_previous_day2"]
    path = tmp_path / "previous.json"
    h = {"time": UTC.strftime("%Y-%m-%dT%H:%M").to_list(), METRIC: [None] + [0.1] * (len(UTC) - 1)}
    rows = [
        {
            "location_id": i,
            "hourly": h,
            "hourly_units": {"time": "iso8601", METRIC: "mm"},
            "latitude": 40.78,
            "longitude": -73.97,
            "timezone": "GMT",
            "utc_offset_seconds": 0,
        }
        for i in range(4)
    ]
    path.write_text(json.dumps(rows))
    a, g = parse(path, points())
    assert np.isnan(a[0]).all() and g["hours"] == len(UTC)
    for update in (
        {"location_id": 3},
        {"timezone": "EDT"},
        {"longitude": -74.9},
        {"hourly_units": {"time": "iso8601", METRIC: "inch"}},
        {"hourly": dict(h, time=h["time"][1:])},
    ):
        path.write_text(json.dumps([rows[0] | update, *rows[1:]]))
        with pytest.raises(ValueError):
            parse(path, points())
    with pytest.raises(ValueError):
        archive("best_match", points())


def test_preceding_hour_alignment_and_strict_missingness():
    a = np.zeros((len(UTC), len(SITES)))
    a[5:7, 0] = [10, 3]
    a[29:31, 0] = [5, 1]
    a[10, 2] = np.nan
    a[-19, 1] = 7
    y = totals(a)
    assert y[0, 0] == 8 and y[1, 0] == 1
    assert np.isnan(y[0, 2])
    assert totals(a, 4)[0, 0] == 13
    assert y[-1, 1] == 7
    with pytest.raises(ValueError):
        totals(a[:-1])


def test_unchanged_fit_when_replacing_entire_evaluation_year():
    rng = np.random.default_rng(42)
    measured = rng.gamma(0.38, 7, (len(DAYS), len(SITES)))
    a = measured * rng.uniform(0.2, 1.8, measured.shape)
    b = measured * rng.uniform(0.1, 2, measured.shape)
    a[-1, 1] = np.nan
    model, scores, series = study(a, b, measured)
    assert scores["test"]["dry"]["n"] == 1459
    assert np.isnan(series["estimate"][-1, 1]) and np.isnan(series["lower"][-1, 1])
    assert sum(model["groups"]) == model["calibration"]
    measured[DAYS.year == 2025] = 0
    frozen, updates, revised = study(a, b, measured)
    assert model == frozen and scores["test"] != updates["test"]
    assert updates["wet"] == {}
    np.testing.assert_equal(series["estimate"], revised["estimate"])
    assert strata(np.array([0.5, 1, 9, 10])).tolist() == [0, 1, 1, 2]
    with pytest.raises(ValueError):
        predictors(-a, b)
