from copy import deepcopy

import numpy as np
import pytest

from geomind.forecasting.features import Features
from geomind.lifecycle.gates import contract, gates, predict, validate
from geomind.lifecycle.package import (
    load_package,
    location,
    require_eligible,
    train_candidate,
    verify,
)


@pytest.fixture
def trial(panel, tmp_path):
    f = Features(panel)
    receipt = train_candidate(tmp_path, f, 60, 80, 1)
    return f, receipt["id"]


def test_complete_revalidation_and_period_support(trial, tmp_path):
    f, identifier = trial
    card, model = load_package(tmp_path, identifier)
    v = card["validation"]
    assert v["embargo_n"] == 4 * f.N and v["provisional_n"] == (2 * 96 - 4) * f.N
    assert v["readiness"]["model"]["n"] == (96 - 4) * f.N
    assert v["selection"]["model"]["n"] == (4 * 96 - 4) * f.N
    assert sum(v["intervals"]["sizes"]) == (3 * 96 - 4) * f.N
    assert all(gates(v).values())
    assert verify(tmp_path, identifier, f, 60) == card
    assert train_candidate(tmp_path, f, 60, 80, 1)["id"] == identifier
    x = f.design(np.array([2400]), np.array([1]), 60)
    with pytest.raises(ValueError, match="Feature"):
        predict(model, x[x.columns[::-1]])


def test_future_labels_never_affect_training_or_decision(trial, tmp_path):
    f, identifier = trial
    p = f.panel
    p.counts[p.offset(p.study.test) :] = 9999
    assert train_candidate(tmp_path, Features(p), 60, 80, 1)["id"] == identifier
    with pytest.raises(ValueError, match="Incompatible"):
        verify(tmp_path, identifier, f, 30)


def test_fail_closed_on_corruption_or_weakened_results(trial, tmp_path):
    f, identifier = trial
    card, model = load_package(tmp_path, identifier)
    bad = deepcopy(card)
    bad["validation"]["readiness"]["model"]["coverage"] = 0.1
    with pytest.raises(ValueError, match="gates"):
        require_eligible(bad, contract(f, 60))
    bad["validation"]["selection"]["model"]["mae"] = float("nan")
    with pytest.raises(ValueError, match="metric"):
        gates(bad["validation"])
    bad = deepcopy(card)
    bad["validation"]["intervals"]["widths"][0] = -0.1
    with pytest.raises(ValueError, match="intervals"):
        require_eligible(bad, contract(f, 60))
    with pytest.raises(ValueError, match="release ID"):
        location(tmp_path, "../card.json")
    (location(tmp_path, identifier) / "model.txt").write_bytes(b"wrong")
    with pytest.raises(ValueError, match="integrity"):
        load_package(tmp_path, identifier)
    f.panel.counts[f.panel.offset(f.panel.study.validation) + 10] = np.nan
    with pytest.raises(ValueError, match="support"):
        validate(Features(f.panel), model, 60)


def test_changed_readiness_labels_break_verification(trial, tmp_path):
    f, identifier = trial
    f.panel.counts[f.panel.offset(f.panel.study.test) - 30] = 1000
    with pytest.raises(ValueError, match="reproduce"):
        verify(tmp_path, identifier, Features(f.panel), 60)


def test_weak_fit_is_recorded_but_never_approved(panel, tmp_path):
    f = Features(panel)
    run = train_candidate(tmp_path, f, 60, 19, 1)
    card, _ = load_package(tmp_path, run["id"])
    assert not card["validation"]["checks"]["mae"]
    with pytest.raises(ValueError, match="Validation gates failed"):
        verify(tmp_path, run["id"], f, 60)
