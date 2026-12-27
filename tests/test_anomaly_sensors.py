from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pytest

from geomind.anomalies.quality import Delivery, Quality, flat_runs, status
from geomind.anomalies.sensors import FILES, TARGETS, measurement, summarize, tails
from geomind.config import NY
from geomind.io import read_json, verify_bundle


def test_explicit_delays_need_recorded_receipt_and_follow_elapsed_time():
    t = datetime(2024, 3, 10, 1, 55, tzinfo=NY)
    end = datetime(2024, 3, 10, 3, 5, tzinfo=NY)
    assert Delivery(t, None, timedelta()).late() is None
    assert not Delivery(t, end, timedelta(minutes=10)).late()
    delayed = Delivery(t, end.astimezone(UTC), timedelta(minutes=9))
    assert delayed.late()
    assert status(3, delivery=delayed) == Quality.LATE
    assert status(3, repeated=True) == Quality.REPEATED
    assert status(None, failed=True) == Quality.FAILED
    assert status(None) == status(np.nan) == Quality.MISSING
    assert status(0, invalid=True) == status(np.inf) == Quality.INVALID
    assert status(0, supported=False) == Quality.UNSUPPORTED
    assert status(0) == Quality.OK
    for item in (
        Delivery(end, t, timedelta()),
        Delivery(t, t.replace(tzinfo=None), timedelta()),
        Delivery(t.replace(tzinfo=None), None, timedelta()),
    ):
        with pytest.raises(ValueError):
            item.late()


def test_flat_run_is_past_only_and_resets_on_gap_or_change():
    a = np.ones((20, 2))
    b = np.full_like(a, 12.0)
    b[8, 0] = np.nan
    a[10, 1] = 3
    suspect = flat_runs(a, b)
    assert not suspect[:7].any()
    assert suspect[7].all() and not suspect[8, 0]
    assert not suspect[9:16, 0].any() and suspect[16:, 0].all()
    assert not suspect[10:18, 1].any() and suspect[18:, 1].all()
    np.testing.assert_equal(suspect[:10], flat_runs(a[:10], b[:10]))
    with pytest.raises(ValueError):
        flat_runs(a, b[:8])


def test_unobserved_values_and_suspect_readings_cannot_trigger_reviews():
    earlier = np.ones((100, 3))
    earlier[0, 2] = np.nan
    x = np.array([[101.0, 101.0, 101.0], [50, np.nan, 50]])
    out = tails(
        earlier, x, np.full_like(x, 100), abs(x - 100), 10, np.array([[0, 0, 0], [1, 0, 0]], bool)
    )
    assert out["tail"][0, 0] == 1
    assert out["quality"][1, 0] == int(Quality.REPEATED)
    assert out["quality"][1, 1] == int(Quality.MISSING)
    assert np.isnan(out["tail"][1]).all() and not out["direction"].any()
    assert summarize(out)["limited_sites"] == 1
    other = tails(earlier, x, np.full_like(x, 100), abs(x - 100), 10)
    assert other["direction"][1, 0] == -1
    assert other["tail"][1, 0] == pytest.approx(1 / 101)
    broken = np.array([[np.inf, -np.inf, np.nan]])
    q = tails(earlier, broken, np.zeros_like(broken), abs(broken), 10)
    assert q["quality"].tolist() == [[Quality.INVALID, Quality.INVALID, Quality.MISSING]]
    assert not q["direction"].any()


def test_link_and_station_releases_reconcile_with_observation_sources():
    root = Path("data/sample/anomalies/sensors")
    meta = verify_bundle(root, FILES)
    report = read_json(Path("reports/anomaly-sensors.json"))
    assert meta["id"] == report["id"]
    for field in TARGETS:
        s = report["layers"][field]
        with np.load(root / f"{field}.npz", allow_pickle=False) as stored:
            assert s["cells"] == stored["observed"].size == sum(s["quality"].values())
            assert not stored["direction"][stored["quality"] != 0].any()
            if field != "travel":
                values, _ = measurement(Path("data/sample/environment"), field)
                for k, x in values.items():
                    np.testing.assert_equal(stored[k], x)
        if field == "travel":
            assert (
                s["quality"]["missing"]
                == s["cells"] - read_json(Path("data/sample/traffic/manifest.json"))["observed"]
            )
