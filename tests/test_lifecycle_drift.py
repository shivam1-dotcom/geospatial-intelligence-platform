import numpy as np
import pandas as pd
import pytest

from geomind.lifecycle.drift import COLUMNS, Errors, conditional, movement


def make(days: int, quiet: int = 80, shift: int = 0) -> Errors:
    labels = np.repeat(np.arange(days), 100)
    p = np.tile([1.0] * quiet + [10.0] * (100 - quiet), days)
    y = np.where(p == 1.0, 0.0, 12.0) + shift
    return Errors(labels, p, y)


def test_conditional_change_distinguishes_composition_from_shift():
    ref = make(16)
    other = make(7, 20)
    assert (ref.prediction - ref.observed).mean() != (other.prediction - other.observed).mean()
    assert conditional(ref, other, 7)["delta"] == 0
    shifted = conditional(ref, make(7, 20, 2), 7)
    assert shifted["signal"] and shifted["delta"] == pytest.approx(-2)
    assert shifted["interval"] == pytest.approx([-2, -2])
    assert shifted["support"] == {"reference": 1600, "current": 700}
    assert shifted == conditional(ref, make(7, 20, 2), 7)


def test_short_period_and_unmatched_bands_are_descriptive_only():
    result = conditional(make(16), make(2, 100, 4), 6)
    assert result["interval"] is None and not result["signal"] and len(result["bands"]) == 1
    empty = conditional(make(7, 0), make(7, 100), 7)
    assert empty["delta"] is None and not empty["signal"]
    assert empty["support"]["current"] == 0
    bad = make(16)
    bad.prediction[0] = np.nan
    with pytest.raises(ValueError, match="finite"):
        bad.totals()


@pytest.mark.optional
def test_real_evidently_distribution():
    pytest.importorskip("evidently")
    ref = pd.DataFrame({key: np.arange(200, dtype="f") for key in COLUMNS})
    new = ref.copy()
    new.forecast += 10
    baseline, report = movement(ref, new)
    flagged = [c for c in baseline["columns"] if c["signal"]]
    assert len(flagged) == 1 and flagged[0]["column"] == "forecast"
    assert flagged[0]["distance"] == pytest.approx(10 / np.std(ref.forecast))
    assert report.dict()["metrics"][0]["value"]["count"] == 1
    new.iloc[2, 0] = np.nan
    with pytest.raises(ValueError, match="Incomplete"):
        movement(ref, new)


def test_geography_reconciles_to_pooled_losses(panel, tmp_path):
    from geomind.forecasting.features import Features
    from geomind.lifecycle.ledger import Ledger
    from geomind.lifecycle.monitor import Window
    from geomind.lifecycle.package import load_package, train_candidate
    from geomind.lifecycle.serving import Predictor

    ledger = Ledger(tmp_path)
    f = Features(panel)
    run = train_candidate(tmp_path, f, 60, 80, 1)
    card, _ = load_package(tmp_path, run["id"])
    ledger.record(
        run | dict(name="fixture", version=1, run_id="demo", artifact_sha256=card["sha256"])
    )
    ledger.change(
        run["id"],
        action="promote",
        expected=0,
        actor="ops",
        reason="geography test",
        f=f,
        minutes=60,
    )
    period = Window(Predictor(tmp_path, f, ledger.status()), "test", 1)
    keep = period.t > period.t.min() + 5
    pooled = period.summary(keep)["all"]
    spatial = period.geography(keep)
    assert spatial["zone_ids"] == panel.zones.zone_id.tolist()
    assert sum(spatial["n"]) == pooled["n"]
    for metric in ("mae", "bias", "mean_width", "coverage"):
        assert np.average(spatial[metric], weights=spatial["n"]) == pytest.approx(
            pooled[metric], abs=1e-6
        )
    with pytest.raises(ValueError, match="Missing zone"):
        period.geography(period.z > 0)
