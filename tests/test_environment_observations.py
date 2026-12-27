"""Selection, clock and completeness contracts. Values in this test are synthetic."""

import math

import pytest

from geomind.environment.observations import (
    DATES,
    floods,
    normal_day,
    pm25,
    rainfall,
    station_frame,
)
from geomind.environment.sources import COLUMNS


def monitor(**overrides):
    fields = {
        "State Code": "36",
        "County Code": "081",
        "Site Num": "0101",
        "Parameter Code": "88101",
        "POC": "3",
        "Date Local": "2024-02-29",
        "Latitude": "40.7",
        "Longitude": "-73.9",
        "Datum": "WGS84",
        "Sample Duration": "1 HOUR",
        "Units of Measure": "Micrograms/cubic meter (LC)",
        "Observation Count": "18",
        "Observation Percent": "75",
        "Arithmetic Mean": "-0.01",
        "Method Code": "636",
        "Event Type": "Included",
        "Local Site Name": "Sample",
    } | overrides
    return [fields.get(key, "") for key in COLUMNS]


def test_pm_daily_selection_and_method_advisory():
    values, counts = pm25(
        [
            monitor(),
            monitor(**{"Method Code": "236"}),
            monitor(**{"Sample Duration": "24-HR BLK AVG"}),
            monitor(**{"Event Type": "Excluded"}),
            monitor(**{"Observation Count": "17"}),
            monitor(**{"State Code": "72"}),
        ]
    )
    assert len(values) == 1
    assert values[0]["pm25"] == -0.01
    assert counts == {
        "incoming": 6,
        "other_duration": 1,
        "outside": 1,
        "superseded": 1,
        "event_exclusion_variant": 1,
        "negative_retained": 1,
        "exception_retained": 1,
        "incomplete": 1,
    }
    df, qa = station_frame(values, "pm25", counts)
    assert qa["daily_station_range"] == [0, 1]
    assert df.station.iloc[0] == "360810101"
    assert qa["grid_cells_without_readings"] == len(DATES) - 1


@pytest.mark.parametrize(
    "updates",
    [
        {"Datum": "?"},
        {"Arithmetic Mean": "nan"},
        {"Observation Count": "25"},
        {"Longitude": "nan"},
        {"Units of Measure": "ppb"},
        {"Date Local": "2023-02-29"},
    ],
)
def test_invalid_measurement_rejected(updates):
    with pytest.raises(ValueError):
        pm25([monitor(**updates)])


def test_monitor_move_and_overlap_are_not_silent():
    with pytest.raises(ValueError, match="Repeated site"):
        pm25([monitor(), monitor(**{"POC": "2"})])
    values, _ = pm25(
        [monitor(), monitor(**{"Date Local": "2024-03-01", "Latitude": "40.75", "Datum": "NAD83"})]
    )
    with pytest.raises(ValueError, match="location"):
        station_frame(values, "pm25", {})


def test_trace_and_missing_are_distinct():
    def row(d="20240229", q="", m="T", value="0"):
        return ["station", d, "PRCP", value, m, q, "W", "2400"]

    loc = {"point": [-73.9, 40.7], "name": "Test"}
    values, counts = rainfall(
        [
            row(),
            row("20240228", q="Z"),
            row("20240227", m="P"),
            row("20240226", m="", value="21"),
            row("20200101"),
        ],
        loc,
    )
    assert counts["trace"] == 1 and counts["rejected"] == 2
    assert values[0]["trace"] and values[0]["precip_mm"] == 0
    assert math.isclose(values[1]["precip_mm"], 2.1)
    with pytest.raises(ValueError, match="Repeated precipitation"):
        rainfall([row(), row()], loc)
    with pytest.raises(ValueError, match="contradictory"):
        rainfall([row(value="1")], loc)
    with pytest.raises(ValueError):
        normal_day("20250102", "%Y%m%d")


def flood_rows():
    location = dict(
        sensor_id="site",
        latitude="40.65",
        longitude="-73.88",
        date_installed="2023-01-01",
        date_removed="",
        tidally_influenced="Yes",
        lowest_point_height_delta_inches="11",
    )
    event = dict(
        sensor_id="site",
        flood_start_time="2024-02-29T00:15:00.000",
        flood_end_time="2024-02-29T01:05:00.000",
        duration_mins="50",
        duration_above_4_inches_mins="10",
        max_depth_inches="5",
    )
    return location, event


def test_floodnet_utc_and_deployment_support():
    site, event = flood_rows()
    loc, events, qa = floods(
        [site, dict(site, sensor_id="other", date_removed="2024-07-06")], [event]
    )
    assert len(loc) == 2 and qa["reporting"] == 1
    assert qa["full_2024"] == 1 and loc.tidal.all()
    assert events.flood_start_time.dt.tz_convert("America/New_York").dt.day.iloc[0] == 28


@pytest.mark.parametrize(
    "update",
    [
        {"sensor_id": "bad"},
        {"max_depth_inches": "-1"},
        {"duration_mins": "55"},
        {"duration_above_4_inches_mins": "51"},
        {"flood_start_time": "2022-12-01"},
    ],
)
def test_bad_flood_event_fails(update):
    site, event = flood_rows()
    with pytest.raises(ValueError):
        floods([site], [event | update])


def test_outside_deployment_and_duplicates():
    site, event = flood_rows()
    with pytest.raises(ValueError, match="deployment"):
        floods([dict(site, date_removed="2024-02-28")], [event])
    with pytest.raises(ValueError, match="Repeated event"):
        floods([site], [event, event])
