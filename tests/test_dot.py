import csv
import gzip
from math import nan

import numpy as np
import pandas as pd
import pytest

from geomind.ingestion.dot import SPEED_FIELDS, START
from geomind.traffic.links import catalog, decode, normalize, proximity, select, shape
from geomind.traffic.prepare import aggregate, clean_day, recorder


def encode(points):
    def emit(n):
        x = 2 * n if n >= 0 else -2 * n - 1
        while x > 31:
            yield chr(63 + 32 + (x & 31))
            x >>= 5
        yield chr(63 + x)

    old = [0, 0]
    result = ""
    for point in points:
        for i, v in enumerate(point[::-1]):
            val = round(v * 1e5)
            result += "".join(emit(val - old[i]))
            old[i] = val
    return result


def test_sensor_lines_and_adjacency():
    points = [(-73.99, 40.75), (-74.0, 40.752), (-74.001, 40.753)]
    text = encode(points)
    assert decode(text) == points and shape(text)[1] > 900
    with pytest.raises(ValueError):
        decode(text + "~")
    with pytest.raises(ValueError):
        shape(encode([(-74.0, 40.75), (0.0, 0.0)]))
    entry = {
        "link_id": "1",
        "encoded_poly_line": text,
        "link_name": "ABC",
        "borough": "test",
        "link_points": " ".join(f"{y},{x}" for x, y in points),
    }
    info, counts = catalog([entry, entry, entry | {"link_id": "2", "encoded_poly_line": "!"}])
    assert counts["valid_lines"] == 1 and len(info) == 1
    links = [info[1], info[1], {"geometry": {"coordinates": [(-73.7, 40.7), (-73.69, 40.71)]}}]
    np.testing.assert_equal(proximity(links), [[0, 1, 0], [1, 0, 0], [0, 0, 0]])


def test_escape_variants_need_agreement_and_two_anchors():
    points = [(-73.99, 40.75), (-73.99063, 40.75), (-74.0, 40.75)]
    text = encode(points)
    assert "|" in text
    entry = {
        "link_id": "1",
        "link_name": "T",
        "borough": "Q",
        "link_points": "40.75,-73.99 bad 40.75,-74",
    }
    pair = [entry | {"encoded_poly_line": text.replace("|", "\\" * n + "|")} for n in [6, 8]]
    assert normalize("\\" * 9 + "|") == "\\|"
    assert normalize("\\c\\|") == "\\c\\|"
    assert catalog(pair)[1]["repaired_and_valid"] == 1
    assert not catalog(pair[:1])[0]
    assert not catalog([r | {"link_points": "40.75,-73.99 40.89,-74.1"} for r in pair])[0]
    assert not catalog([pair[0], pair[1] | {"link_name": "Something else"}])[0]


def test_two_stage_eligibility_only_uses_training():
    info = {1: {"metres": 1400}, 2: {"metres": 8000}, 3: {"metres": 1400}}
    speed = np.array([[29.0, 30.0, nan], [30.0, 31.0, nan], [31.0, 30.0, 29.0], [90.0, 40.0, 30.0]])
    travel = np.full(speed.shape, 100.0)
    use, report = select(info, [1, 2, 3], speed, travel, 3)
    assert use == [0]
    assert [row["decision"] for row in report] == ["accepted", "inconsistent_distance", "sparse"]
    speed[3] = 0
    assert select(info, [1, 2, 3], speed, travel, 3) == (use, report)


def test_canonical_reports(tmp_path):
    path = tmp_path / "day.csv.gz"
    row = ["2024-05-01T00:02:00.000", "7", 34, 90, -101, "test", "Q", "ok"]
    with gzip.open(path, "wt", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(SPEED_FIELDS)
        writer.writerows(
            [
                row,
                row,
                ["2024-05-01T00:07:00.000", "7", 44, *row[3:]],
                ["2024-05-01T00:09:00.000", "7", 43, *row[3:]],
                ["2024-05-01T00:09:00.000", "7", 42, *row[3:]],
                [row[0], "7", 0, *row[3:]],
                [row[0], "7", 101, *row[3:]],
                [*row[:-1], "changed"],
                ["bad", *row[1:]],
                ["2024-05-02T00:00:00", *row[1:]],
            ]
        )
    valid, stats, ids = clean_day(path, START, {7: {"raw": "ok", "name": "test"}})
    assert ids == {7}
    assert stats["rows"] == 10 and stats["retained"] == 2
    assert stats["exclusions"]["conflicting_duplicates"] == 2
    assert stats["exclusions"]["identical_duplicates"] == 1
    summary = aggregate(valid)
    assert (
        summary.bin.tolist() == [0] and summary.mph.tolist() == [39.0] and summary.n.tolist() == [2]
    )


def test_recorder_projection_and_missing_intervals():
    example = {
        "yr": "2024",
        "m": 3,
        "d": 10,
        "hh": 3,
        "mm": 0,
        "vol": "0",
        "wktgeom": "POINT (987494.3 186821.4)",
        "segmentid": 1,
        "requestid": 11,
        "direction": "EB",
        "boro": "BK",
        "street": "test",
        "fromst": "a",
        "tost": "b",
    }
    output, counts = recorder(
        pd.DataFrame(
            [
                example,
                example,
                example | {"vol": "-1"},
                example | {"wktgeom": "POINT (0 0)"},
                example | {"hh": 2},
                example | {"mm": 55},
            ]
        )
    )
    assert counts["excluded"] == {"location": 1, "timestamp": 2, "volume": 1}
    assert counts["duplicates"] == 1 and counts["retained"] == 1
    assert output.vehicles.tolist() == [0] and -74.01 < output.lon.iloc[0] < -73.96
