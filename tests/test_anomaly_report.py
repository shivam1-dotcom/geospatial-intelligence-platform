from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from geomind.anomalies.assessment import case_studies, evaluate
from geomind.anomalies.ranks import COLUMNS, calibrate
from geomind.io import read_json, verify_bundle


def test_documented_comparison_periods_and_both_event_polarities():
    dates = pd.date_range(
        "2024-06-01", "2024-07-01", freq="15min", inclusive="left", tz="America/New_York"
    )
    ids = [43, 161, 162, 163, 236, 237, 90, 113, 114, 158, 234, 249]
    raw = np.ones((300 + len(dates), len(ids), 9))
    raw[300:][(dates.day == 9) & (dates.hour == 11), 0] = 100
    raw[300:][(dates.day == 30) & (dates.hour == 16), 7] = 100
    ranks, _, den = calibrate(raw, 150, 300)
    mu = np.ones((len(dates), len(ids))) * 10
    y = mu.copy()
    y[(dates.day == 9) & (dates.hour == 11), 0] = 30
    y[(dates.day == 30) & (dates.hour == 16), 7] = 1
    report, flags = evaluate(dates, ids, y, mu, (y - mu) / 3, ranks, den)
    assert report["episodes"] == 2
    assert flags.sum() == 0 and abs(flags).sum() == 8
    assert report["reviews"]["ensemble"]["up"] == 4
    assert report["reviews"]["ensemble"]["down"] == 4
    a, b = report["event_windows"]
    assert a["event"]["spikes"] == b["event"]["declines"] == 4
    for item in (a, b):
        assert len(item["comparisons"]) == 4
        assert item["other_sundays_mean"]["reviews"] == 0
    with pytest.raises(ValueError):
        case_studies(dates[:500], ids, y[:500], flags[:500])


def test_manifest_and_challenge_isolation():
    folder = Path("data/sample/anomalies/demand")
    meta = verify_bundle(folder, ("ranks.npz", "signals.npz"))
    r = read_json(Path("reports/anomaly-evaluation.json"))
    raw = r["observations"]
    assert meta["id"] == r["release"] and raw["n"] == 30 * 96 * 263
    with (
        np.load(folder / "signals.npz", allow_pickle=False) as outputs,
        np.load(folder / "ranks.npz", allow_pickle=False) as ranks,
    ):
        count = outputs["direction"]
        assert count.size == raw["n"]
        assert set(ranks.files) == set(COLUMNS)
        for k, d in zip(COLUMNS, meta["denominators"], strict=True):
            current = ranks[k]
            assert current.shape == count.shape and np.all((current > 0) & (current <= d))
            assert (current / d <= 0.01).sum() == raw["reviews"][k]["tail_count"]
        assert (count > 0).sum() == raw["reviews"]["ensemble"]["up"]
        assert (count < 0).sum() == raw["reviews"]["ensemble"]["down"]
        assert np.array_equal(
            abs(count).reshape(30, -1).sum(1), [d["reviews"] for d in raw["by_day"]]
        )
    for metric in raw["reviews"].values():
        assert metric["up"] + metric["down"] == metric["reviews"] <= metric["tail_count"]
    assert sum(group["n"] for group in raw["by_mean_from"].values()) == raw["n"]
    assert r["challenges"]["natural_rank_alignment"] == "exact"
    assert r["challenges"]["n"] <= r["challenges"]["eligible"]
