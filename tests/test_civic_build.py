"""Checks for territorial support, inventory semantics and non-additive permit counts."""

from contextlib import contextmanager
from pathlib import Path

import numpy as np
import pytest
from shapely import box

from geomind.geospatial import civic_build as build
from geomind.geospatial.civic import FULL_STREET, ZONES, Civic, reconcile
from geomind.ingestion.civic import CRASHES, METERS, PERMITS, RECEIPT
from geomind.io import read_json, write_json

DEMO = Path("data/sample/nyc")
META = DEMO / "snapshot.json"


def test_mixed_coordinate_provenance():
    points = [
        ("0", "0"),
        ("", "2"),
        ("1", ""),
        ("nan", "3"),
        ("-999", "1"),
        ("abc", "1"),
        ("1", "0.5"),
        ("0.5", "0.5"),
        ("0.5", "1.1"),
    ]
    labels, stats = build.mapped(
        [{"long": x, "lat": y} for x, y in points],
        np.array([box(i, 0, i + 1, 1) for i in range(len(ZONES))]),
    )
    assert labels.tolist() == [0, 0, 0, 0, 0, 0, 1, 1, 0]
    assert stats["ties"] == 1 and stats["mapped"] == 2
    assert stats["unplaced"] == {"invalid": 3, "missing": 2, "outside": 1, "zero_pair": 1}
    assert build.district("manHAtTaN ") == 3
    with pytest.raises(ValueError, match="borough"):
        build.district("outside NYC")


def test_monthly_permit_union_and_invalid_duration(tmp_path, monkeypatch):
    def item(month, day, end, area="Manhattan"):
        a = f"2024-{month:02}-{day:02}T12:00:00"
        b = f"2024-{month:02}-{day:02}T{end:02}:00:00"
        return month, dict(
            event_id="001",
            start_date_time=a,
            end_date_time=b,
            event_borough=area,
            event_type="Unit example",
            street_closure_type="Full Street Closure",
        )

    rows = [item(1, 1, 11), item(1, 15, 12), item(2, 1, 14)]
    monkeypatch.setattr(build, "records", lambda h, a: iter(rows))
    cube, stats = build.permits(tmp_path)
    assert stats["multi_month_ids"] == stats["zero_duration"] == stats["end_before_start"] == 1
    assert cube[0, 0, :, 3].tolist() == [1, 3]
    assert cube[1, 0, :, 3].tolist() == [1, 2]
    assert cube[2, -1, :, 3].tolist() == [1, 1]
    assert stats["groups"][-1] == FULL_STREET
    rows.append(item(3, 1, 14, "Queens"))
    with pytest.raises(ValueError, match="spans"):
        build.permits(tmp_path)


def test_drifted_item_keys_and_misdated_inputs_fail(tmp_path, monkeypatch):
    example = [{"objectid": "one"}, {"objectid": "one"}]

    @contextmanager
    def fake_table(*args):
        yield iter(example)

    monkeypatch.setattr(build, "table", fake_table)
    with pytest.raises(ValueError, match="identifier"):
        list(build.records(tmp_path, METERS))
    example[:] = [{"collision_id": "ABC", "crash_date": "2023-12-31"}]
    with pytest.raises(ValueError, match="timestamp"):
        list(build.records(tmp_path, CRASHES))
    example[:] = [{"event_id": "", "start_date_time": "2024-01-01"}]
    with pytest.raises(ValueError, match="identifier"):
        list(build.records(tmp_path, PERMITS))


def test_city_archive_and_exclusions():
    meta = read_json(META)
    layer = Civic(DEMO / "civic", meta)
    x = layer.counts
    assert x["crashes"][0, 0].sum(axis=1).tolist() == [45568, 19384, 26232, 139, 4563, 2247]
    assert x["crashes"][0, 0, 0, 0] == 2880
    assert x["facilities"][0, 0, 0, 0] == 828
    assert x["meters"][0, 0, 0, 1:].sum() == 15598
    assert x["blockfaces"][0, 0, 0].sum() == 11185
    assert x["permits"][0, 0].sum(axis=1).tolist() == [18019, 130591]
    assert x["permits"][0, -1].sum(axis=1).tolist() == [1275, 1377]
    assert x["permits"][0, 0, 0].sum() < x["permits"][1:, 0, 0].sum()
    assert all(not a.flags.writeable for a in x.values())
    with pytest.raises(ValueError, match="geography"):
        Civic(DEMO / "civic", {**meta, "dataset": "wrong"})
    with pytest.raises(ValueError, match="study"):
        Civic(DEMO / "civic", {**meta, "zone_ids": [7]})


@pytest.mark.parametrize(
    "key,index",
    [
        ("crashes", (0, 0, 0, 0)),
        ("crashes", (1, 0, 0, 10)),
        ("crashes", (1, 0, 1, 5)),
        ("permits", (0, 0, 0, 1)),
        ("permits", (0, 0, 1, 0)),
        ("facilities", (0, 1, 0, 3)),
        ("meters", (0, 0, 0, 8)),
        ("blockfaces", (0, 1, 0, 3)),
    ],
)
def test_corrupt_aggregate_rejected(key, index):
    study = Civic(DEMO / "civic", read_json(META))
    entry = study.manifest
    values = study.counts[key].copy()
    values[index] += 1
    with pytest.raises(ValueError):
        reconcile(key, values, entry["layers"][key], entry["source_receipt"]["assets"][key])


def test_civic_archive_reproduces_published_bytes_on_every_os(tmp_path):
    from zipfile import ZipFile

    from geomind.arrays import write_npz

    published = DEMO / "civic/counts.npz"
    output = tmp_path / "counts.npz"
    with np.load(published, allow_pickle=False) as data:
        write_npz(output, {name: data[name] for name in data.files})
    assert output.read_bytes() == published.read_bytes()
    with ZipFile(output) as archive:
        assert {member.create_system for member in archive.infolist()} == {0}

    for key, value in (("../escape", np.zeros(1)), ("unsafe", np.array([object()]))):
        with pytest.raises(ValueError):
            write_npz(output, {key: value})
        assert output.read_bytes() == published.read_bytes()


@pytest.mark.real
@pytest.mark.skipif(
    not (Path("data/civic") / RECEIPT).exists(), reason="Local NYC extracts required"
)
def test_rebuild_from_real_sources(tmp_path):
    import shutil

    meta = read_json(META)
    (tmp_path / "snapshot.json").write_bytes(META.read_bytes())
    shutil.copyfile(DEMO / "analysis.parquet", tmp_path / "analysis.parquet")
    r = build.build(Path("data"), tmp_path)
    verified = Civic(tmp_path / "civic", meta)
    assert verified.manifest["id"] == r["id"]
    baseline = read_json(DEMO / "civic" / "manifest.json")
    if baseline["sources"] == r["sources"]:
        assert r["release"] == baseline["release"]
    write_json(tmp_path / "snapshot.json", {**meta, "zone_ids": [7]})
    with pytest.raises(ValueError, match="full NYC"):
        build.build(Path("data"), tmp_path)
