import gzip
import json
from pathlib import Path

import httpx
import pytest

from geomind.ingestion.registry import Source, acquire, resolve
from geomind.transport.extract import category, road, run_stream, speed


def test_driving_semantics() -> None:
    assert road({"highway": "footway"}) is None
    assert road({"highway": "trunk", "access": "private"}) is None
    assert road({"highway": "service", "service": "driveway"}) is None
    assert road({"highway": "motorway"}) == ("motorway", 1, 72.0)
    assert road({"highway": "tertiary", "oneway": "-1"}) == ("tertiary", -1, 25.0)
    assert road({"highway": "residential", "junction": "roundabout", "oneway": "no"})[1] == 0
    assert speed("25 mph", 60) == pytest.approx(34.19856)
    assert speed("signals", 30) == 30
    assert category({"amenity": "hospital"}) == "hospital"
    assert category({"shop": "convenience"}) == "grocery"
    assert category({"shop": "no"}) is None


def test_import_copy_and_cache(tmp_path: Path) -> None:
    source = Source(
        "tiny",
        "https://example.org/file",
        "provider",
        "fixture",
        "test",
        "study",
        "point",
        "snapshot",
        "manual",
        "1",
    )
    original = tmp_path / "source"
    original.write_text("hello")
    with httpx.Client() as client:
        item = acquire(
            tmp_path, source, lambda p: {"n": len(p.read_text())}, client, local=original
        )
        original.write_text("changed")
        assert resolve(tmp_path, source).read_text() == "hello"
        assert acquire(tmp_path, source, lambda _: {}, client) == item


@pytest.mark.optional
def test_stream_on_minimal_osm(tmp_path: Path) -> None:
    pytest.importorskip("osmium")
    file = tmp_path / "tiny.osm"
    file.write_text(
        """<osm version="0.6" generator="geomind-test">
    <node id="1" lat="40.751" lon="-73.987"><tag k="amenity" v="hospital" /></node>
    <node id="2" lat="40.752" lon="-73.988" />
    <node id="3" lat="40.752" lon="-73.987" />
    <way id="10"><nd ref="1"/><nd ref="2"/><tag k="highway" v="primary"/><tag k="name" v="Example"/></way>
    <way id="11"><nd ref="2"/><nd ref="3"/><tag k="highway" v="residential"/><tag k="oneway" v="yes"/></way>
    <way id="12"><nd ref="1"/><nd ref="2"/><nd ref="3"/><nd ref="1"/><tag k="building" v="yes"/></way>
    <relation id="21"><member type="way" ref="10" role="from"/><member type="node" ref="2" role="via"/>
    <member type="way" ref="11" role="to"/><tag k="type" v="restriction"/><tag k="restriction" v="no_left_turn"/></relation>
    </osm>""",
        encoding="utf-8",
    )
    record = run_stream(file, tmp_path)
    (tmp_path / "locations.idx").unlink(missing_ok=True)
    assert record["counts"]["drivable_ways"] == 2
    assert record["counts"]["simple_turn_rules_statewide"] == 1
    assert record["places"]["hospital"] == 1 and record["counts"]["buildings"] == 1
    with gzip.open(tmp_path / "ways.jsonl.gz", "rt") as handle:
        line = json.loads(handle.readline())
    assert line[5][0] == [1, -739870000, 407510000]
