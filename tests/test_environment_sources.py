"""No network dependency. Synthetic rows exercise only the file contracts."""

import csv
import io
import zipfile
from urllib.parse import parse_qs, urlsplit

import pytest

from geomind.environment import sources as s


def test_federal_contracts_and_limits():
    sources = [src for src, _ in s.specifications()]
    assert len(sources) == len({src.name for src in sources}) == 12
    assert all(src.url.startswith("https://") and src.attribution for src in sources)
    for f, args in [
        (s.dem, ("other",)),
        (s.dem, ("n41w075", "txt")),
        (s.noaa, ("test",)),
        (s.air, (2017,)),
    ]:
        with pytest.raises(ValueError):
            f(*args)
    for flag, fields in ((True, s.OBS), (False, s.SITE)):
        query = parse_qs(urlsplit(s.flood(flag).url).query)
        assert query["$select"] == [",".join(fields)]
        assert "2025-01-01" in query["$where"][0]
        assert "profile" not in query["$select"][0]


def test_zip_contract_rejects_extra_members_and_year_drift(tmp_path):
    path = tmp_path / "air.zip"

    def write(year, extra=False):
        output = io.StringIO()
        row = [""] * len(s.COLUMNS)
        row[3] = "88101"
        row[11] = str(year) + "-03-01"
        csv.writer(output).writerows([s.COLUMNS, row])
        with zipfile.ZipFile(path, "w") as file:
            if extra:
                file.writestr("unexpected.txt", "other")
            file.writestr("daily_88101_2023.csv", output.getvalue())

    write(2023)
    assert s.air_check(path, 2023)["rows"] == 1
    write(2024)
    with pytest.raises(ValueError, match="record"):
        s.air_check(path, 2023)
    write(2023, True)
    with pytest.raises(ValueError, match="archive"):
        s.air_check(path, 2023)


def test_fixed_width_metadata_and_precipitation(tmp_path):
    file = tmp_path / "inventory"
    lines = [code + "  40.7794  -73.8803    3.0 NY TEST POINT" for code in s.GAUGES]
    file.write_text("\n".join(lines))
    assert s.inventory(file)["stations"][s.GAUGES[0]]["name"] == "TEST POINT"
    for anomaly in [
        lines + lines[:1],
        lines[:-1],
        [line.replace("40.77", "80.77") for line in lines],
    ]:
        file.write_text("\n".join(anomaly))
        with pytest.raises(ValueError):
            s.inventory(file)
    csvfile = tmp_path / "station"
    csvfile.write_text(",".join(s.GHCN) + "\n" + s.GAUGES[0] + ",20240229,PRCP,0,T,,W,2400\n")
    assert s.station_check(csvfile, s.GAUGES[0])["selected_prcp"] == 1
    with pytest.raises(ValueError, match="station"):
        s.station_check(csvfile, s.GAUGES[1])


def test_elevation_reference_validation(tmp_path):
    tile = "n41w075"
    file = tmp_path / "test.xml"
    file.write_text(
        "<record><title>USGS n41w075</title><pubdate>20221115</pubdate>"
        "<begdate>20170415</begdate><enddate>20180427</enddate>"
        "<horizdn>North American Datum of 1983</horizdn>"
        "<altdatum>North American Vertical Datum of 1988</altdatum>"
        "<altunits>meters</altunits></record>"
    )
    assert s.dem_info(file, tile)["pubdate"] == s.TILES[tile]
    file.write_text(file.read_text().replace("meters", "feet"))
    with pytest.raises(ValueError, match="reference"):
        s.dem_info(file, tile)


def test_elevation_rejects_a_different_grid(tmp_path):
    rio = pytest.importorskip("rasterio")
    file = tmp_path / "wrong.tif"
    with rio.open(
        file,
        "w",
        driver="GTiff",
        dtype="float32",
        nodata=-999999,
        height=100,
        width=50,
        count=1,
        crs="EPSG:4269",
        transform=rio.transform.from_origin(-75, 41, 1 / 3600, 1 / 3600),
    ):
        pass
    with pytest.raises(ValueError, match="elevation grid"):
        s.dem_check(file, "n41w075")
