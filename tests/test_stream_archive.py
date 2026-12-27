"""Replay release rules over the actual study, including the missing spring hour."""

from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pytest

from backend.snapshot import Snapshot
from geomind.streaming.archive import Archive
from geomind.streaming.events import (
    Position,
    Prediction,
    Review,
    Traffic,
    Weather,
    ZoneCount,
    parse,
)

SAMPLE = Path("data/sample/nyc")


@pytest.fixture(scope="module")
def archive():
    return Archive(Snapshot(SAMPLE))


def test_real_frame_clock_and_privacy(archive: Archive):
    stamp = datetime.fromisoformat("2024-06-18T00:00:00-04:00")
    i = archive.index(stamp)
    f = archive.frame(i)
    assert f.historical and f.issue == stamp
    assert f.released.start == stamp - timedelta(minutes=30)
    assert f.released.end == f.forecast.observed_through == stamp - timedelta(minutes=15)
    assert f.released.pickups == archive.data.pickups[i - 2].tolist()
    assert f.released.arrivals == archive.data.arrivals[i - 2].tolist()
    assert f.traffic_start == f.released.end and len(f.traffic) > 60
    assert all(w.day.isoformat() == "2024-06-16" for w in f.weather)
    assert np.isclose(
        sum(f.forecast.expected), archive.data.forecasts.at(i, 15, "lightgbm")[0].sum()
    )
    events = list(archive.events(i))
    assert all(
        e == parse(e.wire()) and e.available_at == stamp and e.occurred_at <= stamp for e in events
    )
    assert len({e.identity() for e in events}) == len(events)
    counts = Counter(type(e.data) for e in events)
    assert counts[ZoneCount] == counts[Prediction] == 263
    assert counts[Weather] == len(f.weather) == 5 and counts[Position] == 1
    assert counts[Traffic] == len(f.traffic) and counts[Review] == len(f.released.reviews)
    assert not any(isinstance(e.data, Weather) for e in archive.events(i + 1))
    assert sum(archive.frame(i + 2).released.pickups) == 587
    assert sum(archive.frame(i + 3).released.pickups) == 435
    assert (
        archive.frame(i, 60, "xgboost").forecast.run == archive.data.forecasts.run("xgboost")["id"]
    )
    assert any(e.data.kind == "prediction" for e in archive.events(i, 30, "stgcn"))


def test_observations_cannot_read_forward(archive: Archive, monkeypatch):
    i = archive.index(datetime.fromisoformat("2024-06-20T09:00:00-04:00"))
    before = archive.frame(i, 30)
    for field in ("pickups", "arrivals"):
        copy = getattr(archive.data, field).copy()
        copy[i - 1 :] = 999999
        monkeypatch.setattr(archive.data, field, copy)
    archive.frame.cache_clear()
    assert archive.frame(i, 30) == before
    assert sum(archive.frame(i + 1).released.pickups) == 263 * 999999
    assert archive.frame(i, 30).released.review_available
    archive.frame.cache_clear()


def test_edges_gaps_and_reviews(archive: Archive):
    assert archive.frame(0).released is None and archive.frame(1).released is None
    jan = archive.frame(2)
    assert jan.forecast is jan.traffic_start is None
    assert not jan.released.review_available and not jan.released.reviews
    june = archive.data.meta["test_start"]
    assert archive.frame(june - 1).forecast is None and archive.frame(june).forecast
    assert not archive.frame(june + 1).released.review_available
    assert archive.frame(june + 2).released.review_available
    assert archive.frame(len(archive.data.pickups) - 1, 60).forecast is None
    idx = int(np.flatnonzero(np.any(archive.flags != 0, axis=1))[0])
    flagged = archive.frame(june + idx + 2).released
    assert len(flagged.reviews) == np.count_nonzero(archive.flags[idx])
    first = archive.index(archive.first_link)
    assert archive.frame(first).traffic_start is None
    gap = int(np.flatnonzero(~np.isfinite(archive.roads.arrays["seconds"]).all(axis=1))[0])
    f = archive.frame(first + gap + 1)
    missing = [w for w in f.warnings if w.code == "missing-link"]
    assert len(f.traffic) + len(missing) == 76 and missing
    assert {w.entity for w in missing}.isdisjoint({r.link for r in f.traffic})
    for idx, h, m in [
        (-1, 15, None),
        (len(archive.data.pickups), 15, None),
        (0, 5, None),
        (0, 30, "unknown"),
    ]:
        with pytest.raises(ValueError):
            archive.frame(idx, h, m)


def test_clock_and_geographic_continuity(archive: Archive):
    i = archive.index(datetime.fromisoformat("2024-03-10T01:45:00-05:00"))
    assert archive.frame(i + 1).issue.isoformat() == "2024-03-10T03:00:00-04:00"
    assert archive.frame(i + 2).released.start.isoformat() == "2024-03-10T01:45:00-05:00"
    assert archive.frame(i + 2).released.end.isoformat() == "2024-03-10T03:00:00-04:00"
    for stamp in [
        datetime.now(),
        datetime(2024, 2, 1, 12, 2, tzinfo=UTC),
        datetime(2024, 7, 2, tzinfo=UTC),
    ]:
        with pytest.raises(ValueError):
            archive.index(stamp)
    s = archive.shuttle
    assert s.position(0) == s.position(s.duration)
    assert np.all(np.diff(s.points[:, 0]) > 0)
    assert np.count_nonzero(np.isclose(np.diff(s.points[:, 0]), 120)) == 2
    assert s.position(0) != s.position(900)
    c = archive.context()
    assert c["shuttle"]["simulated"] and c["historical"] and "test" not in c
    assert c["versions"]["mobility"] == archive.data.meta["dataset"]
