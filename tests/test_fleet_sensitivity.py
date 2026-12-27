"""Keep all contribution assumptions and cost deltas on the same resamples."""

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from geomind.fleet.sensitivity import blocks, contrast, matched
from geomind.io import read_json
from scripts.fleet_economics import REPORT, study


def test_secondary_study_from_published_pairs():
    actual = study()
    assert actual == read_json(REPORT)
    assert actual["policy_rows"] == 5 * actual["matched_scenarios"] == 1800
    result = actual["comparisons"]
    first = result["forecast_vs_stay"]
    assert first["dates_more_served"] == 30
    assert first["served"]["estimate"] == pytest.approx(76.425)
    assert 5 < first["crossover_usd"]["estimate"] < 6
    assert result["forecast_vs_historical"]["crossover_usd"] is None
    second = result["robust_vs_forecast"]
    assert second["cost"]["high"] < 0 and second["served"]["high"] < 0
    assert second["contribution_sensitivity_usd"]["0"]["low"] == -second["cost"]["high"]


def test_cluster_order_and_stable_division():
    draws = blocks(30)
    assert draws.shape == (5000, 30)
    assert np.all(np.diff(draws.reshape(-1, 3), axis=1) % 30 == 1)
    assert np.array_equal(draws, blocks(30))
    with pytest.raises(ValueError, match="Insufficient"):
        blocks(1)
    paired = np.tile([2, 3, 10], (30, 1))
    result = contrast(paired, draws)
    assert set(result["crossover_usd"].values()) == {5}
    assert set(result["contribution_sensitivity_usd"]["5"].values()) == {0}
    assert contrast(-paired, draws)["crossover_usd"] == result["crossover_usd"]
    assert contrast(np.zeros_like(paired), draws)["crossover_usd"] is None
    with pytest.raises(ValueError, match="paired daily"):
        contrast(paired[:, 0], draws)


@pytest.mark.parametrize(
    ("field", "change", "error"),
    [
        ("seed", 1, "One row"),
        ("vehicles", 1, "fleet"),
        ("served", 1, "Unbalanced"),
        ("requests", 0.5, "integer"),
        ("cost", 1, "Movement"),
        ("paired", 1, "different request"),
        ("negative", -1, "Invalid"),
        ("moved", 1, "source study"),
        ("missing", 0, "schema"),
        ("duplicate", 0, "One row"),
    ],
)
def test_fail_closed_on_unpaired_or_nonphysical_inputs(field, change, error):
    receipt = read_json(Path("reports/fleet-study.json"))
    rows = pd.read_csv("reports/fleet-paired.csv")
    if field == "paired":
        rows.loc[1, ["served", "requests"]] += 1
    elif field == "negative":
        rows.loc[1, "served"] = change
    elif field == "missing":
        rows = rows.drop(columns=["served"])
    elif field == "duplicate":
        rows.loc[1] = rows.loc[0]
    else:
        if field == "requests":
            rows[field] = rows[field].astype(float)
        rows.loc[1, field] += change
    with pytest.raises(ValueError, match=error):
        matched(rows, receipt)
