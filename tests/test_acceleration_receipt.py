"""Verify published benchmark accounting without importing CUDA libraries."""

from pathlib import Path

import pytest

from geomind.io import read_json
from pipelines.accelerator_audit import audit, verify_pairs, verify_table

SOURCE = Path("reports/acceleration.json")


def test_public_summary_reproduced_without_a_gpu():
    report = audit(SOURCE)
    assert report["engines"] == 14 and report["warm_calls"] == 210 and report["measurements"] == 42
    assert report["gpu_pairs"] == 24
    assert report["ineligible"] == [dict(task="boost", base="xgb-cpu", other="xgb-cuda", size=8192)]
    assert not report["all_equivalent"] and report["raw_checks"] is None
    verified = read_json(SOURCE.with_name("acceleration-audit.json"))
    assert report == dict(verified, raw_checks=None)
    assert verified["raw_checks"]["verified_outputs"] == 42
    assert verified["raw_checks"]["recomputed_comparisons"] == 30


@pytest.mark.parametrize("change", ["timing", "worker", "repeat", "device", "path"])
def test_damaged_measurements_rejected(change):
    data = read_json(SOURCE)
    w = data["engines"][0]
    r = w["rows"][0]
    if change == "worker":
        data["engines"].pop()
    elif change == "timing":
        r["times_ms"]["total"]["median"] *= 2
    elif change == "repeat":
        r["measurements_ms"].pop()
    elif change == "device":
        w["device"] = "cuda"
    else:
        r["output"] = "../other.npz"
    with pytest.raises(ValueError):
        verify_table(data)


@pytest.mark.parametrize(
    "change",
    ["inputs", "gate", "missing", "score", "ratio", "suppression", "winner", "margin", "error"],
)
def test_no_shortcuts_to_a_speed_claim(change):
    data = read_json(SOURCE)
    measurements = verify_table(data)
    pair = next(p for p in data["comparisons"] if not p["eligible"])
    if change == "gate":
        pair["eligible"] = True
    elif change == "inputs":
        measurements["group", "polars", 65536]["input"] = "changed"
    elif change == "missing":
        data["comparisons"].remove(pair)
    elif change == "score":
        pair["consistency"]["mae_trial"] += 1
    elif change == "winner":
        data["comparisons"][0]["faster"] = "sloth"
    elif change == "margin":
        pair["consistency"]["mae_margin"] = 50
    elif change == "error":
        pair["consistency"]["mae_change"] = 900
    elif change == "ratio":
        data["comparisons"][0]["median_ratio"] *= 2
    else:
        pair["median_ratio"] = 1
    with pytest.raises(ValueError):
        verify_pairs(data, measurements)
