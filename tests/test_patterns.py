"""Exact all-pair counts, distance support and month/daypart boundaries."""

from pathlib import Path

import numpy as np
import pytest

from geomind.config import Settings
from geomind.io import fingerprint, read_json, write_json
from geomind.lake.patterns import BANDS, FILE, Calendar, Patterns, aggregate, publish

BUNDLE = Path("data/sample/nyc")


def history(bundle=BUNDLE):
    info = read_json(bundle / "snapshot.json")
    with np.load(bundle / "history.npz", allow_pickle=False) as data:
        return info, data["pickups"]


def test_offline_counts_reconcile_in_every_time_block():
    meta, actual = history()
    data = Patterns(BUNDLE / "patterns", meta, actual)
    calendar = data.calendar
    assert calendar.blocks == 48
    assert len(actual) == 17468
    np.testing.assert_array_equal(np.bincount(calendar.month) // 4, [744, 696, 743, 720, 744, 720])
    # Local Sunday, March 10 has no 02:00 hour. No bins are imputed.
    sunday = calendar.date == 69
    assert sunday.sum() == 92 and not np.any(sunday & (calendar.hour == 2))
    assert set(calendar.slot[sunday]) == {20, 21, 22, 23}
    assert int(data.flows.sum()) == int(data.distances.sum()) == int(actual.sum()) == meta["total"]
    matrix = data.flows[:, :, :263].sum(axis=0)
    assert np.count_nonzero(matrix) == 43756
    assert int(matrix.sum()) == 20122087
    for row in read_json(BUNDLE / "flows.json"):
        assert matrix[row["origin"] - 1, row["destination"] - 1] == row["trips"]
    assert data.distances[:, :, -1].sum() == 559
    assert int(data.distances[:, :, 0].sum()) == 353861
    with pytest.raises(ValueError):
        data.flows[0, 0, 0] = 12


@pytest.mark.parametrize(
    "case",
    ["missing", "negative", "wrong_period", "wrong_distance", "wrong_time_zone", "wrong_shape"],
)
def test_missing_or_invalid_counts_fail_closed(case):
    meta, counts = history()
    if case == "wrong_time_zone":
        with pytest.raises(ValueError, match="quarter hours"):
            Calendar(meta | dict(timezone="UTC"))
        return
    days = Calendar(meta)
    with np.load(BUNDLE / "patterns" / FILE, allow_pickle=False) as arrays:
        flows, distances = arrays["flows"], arrays["distances"]
    if case == "negative":
        flows[0, 0, 0] = -1
    elif case == "missing":
        counts[0, 0] = -1
    elif case == "wrong_period":
        flows = flows[::-1]
    elif case == "wrong_distance":
        distances[0, 0, 0] += 1
    elif case == "wrong_shape":
        distances = distances[1:]
    with pytest.raises(ValueError):
        days.check(counts, flows, distances)


def test_loader_checks_compatible_release_hashes_and_aggregates(tmp_path):
    meta, counts = history()
    original = read_json(BUNDLE / "patterns/manifest.json")
    path = tmp_path / FILE
    path.write_bytes((BUNDLE / "patterns" / FILE).read_bytes())
    write_json(tmp_path / "manifest.json", original)
    with pytest.raises(ValueError, match="another study"):
        Patterns(tmp_path, meta | dict(dataset="another"), counts)
    fake = {k: v for k, v in original.items() if k != "id"}
    fake["paired"] += 1
    write_json(tmp_path / "manifest.json", fake | dict(id=fingerprint(fake)))
    with pytest.raises(ValueError, match="totals"):
        Patterns(tmp_path, meta, counts)
    path.write_bytes(b"truncated")
    with pytest.raises(ValueError, match="Integrity"):
        Patterns(tmp_path, meta, counts)


def test_aggregation_handles_valid_zeros_cutoffs_and_unusable_destinations(tmp_path):
    import pandas as pd

    from geomind.lake.silver import silver_path

    cfg = Settings(home=tmp_path, profile="dev")
    cal = Calendar(
        dict(
            start_utc="2024-01-01T05:00:00+00:00",
            minutes=15,
            timezone="America/New_York",
            sources=[dict(month="2024-01")],
            bins=96 * 7,
        )
    )
    path = silver_path(tmp_path, "2024-01")
    path.parent.mkdir(parents=True)
    times = pd.to_datetime(["2024-01-01 05:00:00"] * 8 + ["2024-01-07 23:00:00"] * 2)
    end = list(times + pd.Timedelta(minutes=10))
    end[0] = pd.NaT
    data = pd.DataFrame(
        dict(
            origin=[7] * 9 + [90],
            destination=[None, None, 12, 7, 7, 7, 7, 7, 9, 7],
            pickup_utc=times,
            dropoff_utc=end,
            distance_km=[None, 0, 0.9, 1, 2, 5, 10, 20, 40, 7],
        )
    )
    data.to_parquet(path, index=False)
    flows, distances = aggregate(cfg, cal, [7, 9])
    assert flows.sum() == 9 and flows[0, 0].tolist() == [5, 0, 1, 1, 1] and flows[7, 0, 1] == 1
    assert distances.sum(axis=(0, 1)).tolist() == [1] * len(BANDS)


@pytest.mark.real
def test_real_subset_routes_outside_profile(tmp_path, verification_inputs):
    from geomind.publish import publish_history

    home = verification_inputs / "january" if verification_inputs else Path("data")
    if (
        verification_inputs is None
        and not (home / "silver/yellow/month=2024-01/trips.parquet").is_file()
    ):
        pytest.skip("Local January partition required")
    cfg = Settings(home=home, profile="dev")
    info = publish_history(cfg, tmp_path)
    report = publish(cfg, tmp_path)
    assert report["unresolved"]["outside_study"] > 0
    assert info["total"] == report["paired"] + sum(report["unresolved"].values())
    assert report["id"] == publish(cfg, tmp_path)["id"]
    publish_id = report["id"]
    assert Patterns(tmp_path / "patterns", *history(tmp_path)).id == publish_id
    write_json(tmp_path / "snapshot.json", info | dict(dataset="foreign"))
    with pytest.raises(ValueError, match="differ"):
        publish(cfg, tmp_path)
