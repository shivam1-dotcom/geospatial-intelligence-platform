"""The spatial support and candidate-selection information must not depend on June labels."""

import numpy as np
import pytest
from shapely.geometry import box

from geomind.research.locations import (
    block_days,
    capture_weights,
    density,
    evaluate,
    losses,
    metrics,
    paired,
)
from scripts.location_scale import parent_groups, positions, support


def test_spread_parent_mass_over_eligible_children_with_nonzero_prior():
    group = np.array([11, 11, 11, 22, 30])
    model = density(group, np.array([0, 0, 3, 3]), 0.1)
    np.testing.assert_allclose(model.probability, [0.17, 0.17, 0.17, 0.47, 0.02])
    np.testing.assert_array_equal(model.hits, [2, 2, 2, 2, 0])
    assert metrics(model, np.array([4, 0]))["zero_training_group_fraction"] == 0.5
    assert losses(model, np.array([4]))[0] == pytest.approx(-np.log(0.02))
    assert metrics(density(group, np.array([3]), 1), np.array([4, 0]))[
        "gain_over_uniform_nats"
    ] == pytest.approx(0)
    for events in [np.array([-1]), np.array([5]), np.array([])]:
        with pytest.raises(ValueError):
            density(group, events, 0.1)
        with pytest.raises(ValueError):
            losses(model, events)
    for bad in [0, -0.1, 1.01, np.nan]:
        with pytest.raises(ValueError):
            density(group, np.array([0]), bad)


def test_tie_adjustment_is_fractional_and_label_independent():
    a = np.array([0.5, 0.2, 0.1, 0.2])
    np.testing.assert_allclose(capture_weights(a, 0.5), [1, 0.5, 0, 0.5])
    np.testing.assert_allclose(capture_weights(a[::-1], 0.5)[::-1], [1, 0.5, 0, 0.5])
    np.testing.assert_allclose(capture_weights(np.ones(13) / 13), 0.1)
    np.testing.assert_allclose(capture_weights(a, 1), 1)
    with pytest.raises(ValueError):
        capture_weights(np.array([np.nan]))


def test_calendar_blocks_resample_reports_instead_of_averaging_daily_means():
    days = np.array([0, 0, 0, 1])
    delta = np.array([0.0, 0.0, 0.0, 4.0])
    plans = np.array([[0, 1], [0, 0], [1, 1]])
    r = paired(delta, days, plans)
    assert r["delta_nats"] == 1 and r["dates_tied"] == r["dates_higher"] == 1
    np.testing.assert_allclose([r["low"], r["high"]], np.quantile([1, 0, 4], [0.025, 0.975]))
    a = block_days(30)
    assert a.shape == (1999, 30)
    np.testing.assert_array_equal(a, block_days(30))
    assert np.all(np.diff(a[:, :7], axis=1) % 30 == 1)
    with pytest.raises(ValueError):
        paired(delta, days + 1, plans)
    with pytest.raises(ValueError, match="Empty resampled"):
        paired(delta, days * 0, plans)
    with pytest.raises(ValueError):
        block_days(6)


def test_june_and_gap_month_cannot_select_resolution():
    groups = {s: np.arange(16) // (2 ** (10 - s)) for s in [7, 8, 9, 10]}
    months = np.repeat(np.arange(1, 7), 30)
    days = np.tile(np.arange(1, 31), 6)
    events = np.zeros(180, dtype=np.int64)
    first = evaluate(groups, events, months, days)
    assert first["choice"] == 10 and first["primary"]["high"] < 0
    assert first["june"]["10"]["training_reports"] == 90
    events[months == 4] = 15
    assert evaluate(groups, events, months, days) == first
    events[months == 6] = 5
    changed = evaluate(groups, events, months, days)
    assert changed["choice"] == first["choice"] and changed["may"] == first["may"]
    assert changed["primary"]["low"] > 0
    equal = evaluate(dict.fromkeys(groups, groups[7]), events, months, days)
    assert equal["choice"] == 7 and equal["primary"]["delta_nats"] == 0
    with pytest.raises(ValueError):
        evaluate(groups, events, months, days - 1)


def test_geography_coverage_hierarchy_and_coordinate_order():
    geometry = np.array([box(-74, 40.74, -73.995, 40.745), box(-73.997, 40.742, -73.993, 40.749)])
    cells = support(geometry)
    np.testing.assert_array_equal(cells, support(geometry[::-1]))
    groups = parent_groups(cells)
    assert len(set(groups[7])) <= len(set(groups[9])) <= len(cells)
    np.testing.assert_array_equal(groups[10], cells)
    labels = positions(cells, np.array([[-73.99999, 40.74001], [-73.99301, 40.74899]]))
    assert labels[0] != labels[1]
    with pytest.raises(ValueError, match="outside"):
        positions(cells, np.array([[40.741, -73.999]]))
    with pytest.raises(ValueError):
        positions(cells, np.array([[np.nan, 40.741]]))
    with pytest.raises(ValueError):
        support(np.array([]))
    with pytest.raises(ValueError):
        parent_groups(cells[::-1])
