import gzip

import geopandas as gpd
import numpy as np
import pytest
from shapely import box

from geomind.geospatial.population import (
    ADDITIVE,
    check_values,
    interpolate,
    land_mask,
    read_values,
)
from geomind.ingestion.census import header


def test_sentinel_values_stay_distinct_from_zero(tmp_path):
    path = tmp_path / "table.gz"

    def make(val):
        text = "|".join(header("B01003")) + "\n"
        text += "1400000US36061000100|0|-555555555\n"
        text += f"1400000US36061000200|{val}|12\n"
        text += "1400000US34001000100|87|11\n"
        path.write_bytes(gzip.compress(text.encode()))

    make(-666666666)
    table, f = read_values(path, "B01003")
    assert len(table) == 2 and table.population.iloc[0] == 0 and np.isnan(table.population.iloc[1])
    assert f["population_moe"] == {"-555555555": 1}
    make(-5)
    with pytest.raises(ValueError):
        read_values(path, "B01003")


def land():
    values = {k: [100.0, 50.0, 0.0] for k in ADDITIVE}
    values.update({k + "_moe": [10.0, 10.0, 0.0] for k in ADDITIVE})
    values["work_at_home"] = [0.0, 0.0, 0.0]
    values["unemployed"] = [0.0, 0.0, 0.0]
    df = gpd.GeoDataFrame(
        {"geoid": ["A", "B", "C"], "ALAND": [80, 100, 0], **values},
        geometry=[box(0, 0, 10, 10), box(10, 0, 20, 10), box(-10, 0, 0, 10)],
        crs=32618,
    )
    water = gpd.GeoDataFrame(geometry=[box(0, 0, 2, 10), box(-10, 0, 0, 10)], crs=32618)
    return land_mask(df, water)


def test_water_and_estimates():
    df = land()
    assert len(df) == 2
    np.testing.assert_allclose(df.area, df.ALAND)
    check_values(df)
    df.loc[0, "transit_commuters"] = 150
    with pytest.raises(ValueError):
        check_values(df)


def test_interpolation_reports_uncovered_and_propagates_moe():
    df = land()
    zones = gpd.GeoDataFrame(
        {"zone_id": [1, 2, 3]},
        geometry=[box(2, 0, 6, 10), box(6, 0, 15, 10), box(30, 0, 35, 10)],
        crs=32618,
    )
    _, out, report = interpolate(df, zones)
    assert report["uncovered_population"] == 25
    assert out.population.tolist()[:2] == [50, 75]
    assert np.isnan(out.population[2])
    assert out.population_moe[1] == pytest.approx(np.sqrt(5**2 + 5**2))
    df.loc[0, "population_moe"] = np.nan
    _, out, _ = interpolate(df, zones)
    assert out.population_moe.isna().all()
    with pytest.raises(ValueError):
        interpolate(df, zones.to_crs(4326))


def test_overlap_never_inflates_population():
    zones = gpd.GeoDataFrame({"zone_id": [1, 2]}, geometry=[box(0, 0, 20, 10)] * 2, crs=32618)
    _, out, audit = interpolate(land(), zones)
    assert audit["excess_overlap_m2"] == 180
    assert out.population.tolist() == [75, 75]
