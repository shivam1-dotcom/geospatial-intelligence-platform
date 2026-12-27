import gzip

import httpx
import pytest

from geomind.config import Settings
from geomind.ingestion import dot
from geomind.ingestion import open_nyc as nyc
from geomind.ingestion.registry import resolve


def test_compressed_socrata_round_trip(tmp_path):
    cfg = Settings(home=tmp_path)
    asset = dot.observations(dot.START)
    head = ",".join(dot.SPEED_FIELDS) + "\n"
    body = (
        head
        + '2024-05-01T00:01:00.000,1,34,73,0,"Sample, place",Queens,"40.75,-73.9 40.74,-73.9"\n'
    ).encode()
    hits = []

    def handler(request):
        hits.append(request.url)
        return httpx.Response(
            200, content=gzip.compress(body), headers={"Content-Encoding": "gzip"}
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        first = nyc.download_table(cfg, client, asset, dot.SPEED_FIELDS)
        assert nyc.download_table(cfg, client, asset, dot.SPEED_FIELDS) == first and len(hits) == 1
        second = nyc.download_table(cfg, client, asset, dot.SPEED_FIELDS, True)
        assert second["sha256"] == first["sha256"] and second["schema"]["rows"] == 1
        assert gzip.decompress(resolve(tmp_path, asset).read_bytes()) == body
    with nyc.table(tmp_path, asset) as rows:
        assert next(rows)["link_name"] == "Sample, place"


def test_truncation_and_malformed_table(tmp_path, monkeypatch):
    file = tmp_path / "raw.gz"
    monkeypatch.setattr(nyc, "CAP", 2)
    for raw in (b"x,y\n", b"y,x\n1,2\n", b"x,y\n3\n", b"x,y\n3,4\n5,6\n"):
        file.write_bytes(gzip.compress(raw))
        with pytest.raises(ValueError):
            nyc.inspect_table(file, ("x", "y"))
    file.write_bytes(gzip.compress(b"x,y\n"))
    assert nyc.inspect_table(file, ("x", "y"), nonempty=False)["rows"] == 0


def test_open_data_metadata_contract(tmp_path):
    cfg = Settings(home=tmp_path)
    cat = nyc.catalog(dot.SPEED, dot.PROVIDER, "test")
    payload = {
        "id": dot.SPEED,
        "provenance": "official",
        "name": "NYC",
        "columns": [{"fieldName": "speed", "dataTypeName": "text"}],
    }
    with httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json=payload))
    ) as client:
        record = nyc.metadata(cfg, client, cat, {"speed": "text"})
        assert record["schema"]["dataset"] == dot.SPEED
        with pytest.raises(ValueError):
            nyc.metadata(cfg, client, cat, {"speed": "number"})
        with pytest.raises(ValueError):
            nyc.metadata(cfg, client, cat, {"status": "text"}, True)
    with pytest.raises(ValueError):
        nyc.catalog("/invalid", "abc", "header")
    with pytest.raises(ValueError):
        dot.observations(dot.END)
    with pytest.raises(ValueError):
        dot.counts(7)
    assert len({dot.observations(d).url for d in dot.DAYS}) == 61
    assert "encoded_poly_line" in dot.shapes().url
    total = tmp_path / "totals.csv"
    total.write_text("total,first,last,n\n10,early,late,3\n")
    assert dot.read_totals(total)["rows"] == 10
    total.write_text("total,first,last,n\n0,none,none,0\n")
    with pytest.raises(ValueError):
        dot.read_totals(total)
