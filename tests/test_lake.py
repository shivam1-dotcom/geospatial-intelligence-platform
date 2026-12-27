from datetime import date, datetime
from pathlib import Path

import geopandas as gpd
import pandas as pd
from shapely.geometry import box

from geomind.config import Settings
from geomind.geospatial.zones import zone_path
from geomind.lake.clock import bins
from geomind.lake.gold import aggregate, load_panel
from geomind.lake.session import database
from geomind.lake.silver import clean_month, silver_path


def test_clock_transitions() -> None:
    spring = bins(date(2024, 3, 10), date(2024, 3, 11))
    assert len(spring) == 92 and 2 not in set(spring.wall.dt.hour)
    fall = bins(date(2024, 11, 3), date(2024, 11, 4))
    assert len(fall) == 100 and (~fall.unambiguous).sum() == 8
    assert fall.ts.is_unique and fall.ts.diff().dropna().eq(pd.Timedelta(minutes=15)).all()


def write_rows(tmp_path: Path, month: str = "01") -> Path:
    ts = datetime(2024, int(month), 1 if month == "01" else 10, 2, 2)
    df = pd.DataFrame(
        {
            "tpep_pickup_datetime": [
                ts,
                ts,
                ts,
                ts,
                ts.replace(hour=5),
                None,
                datetime(2023, 1, 1),
            ],
            "PULocationID": [7, 7, 265, 7, 7, 7, 7],
            "DOLocationID": [13, 13, 13, 265, 13, 7, 7],
            "trip_distance": [1.0, 1.0, 1.0, -3.0, 2.0, 2.0, 2.0],
            "fare_amount": [12.0, 12.0, 12.0, -4.0, 12.0, 12.0, 12.0],
        }
    )
    df["tpep_dropoff_datetime"] = df.tpep_pickup_datetime + pd.Timedelta(minutes=12)
    path = tmp_path / "source.parquet"
    df.to_parquet(path, index=False)
    return path


def test_reconcile_quarantine_incremental_and_gaps(tmp_path: Path) -> None:
    cfg = Settings(home=tmp_path, profile="dev")
    path = write_rows(tmp_path)
    summary = clean_month(cfg, "2024-01", path)
    assert summary["accepted"] == 4 and summary["raw"] == 7
    assert summary["possible_duplicate_excess"] == 1
    assert summary["rejected"] == {
        "unmapped_pickup": 1,
        "outside_partition": 1,
        "missing_pickup": 1,
    }
    assert summary["invalid_distance"] == 1 and summary["negative_fare"] == 1
    silver = silver_path(tmp_path, "2024-01")
    mtime = silver.stat().st_mtime_ns
    assert clean_month(cfg, "2024-01", path) == summary
    assert silver.stat().st_mtime_ns == mtime
    data = pd.read_parquet(silver)
    assert data.distance_km.max().round(4) == round(3.218688, 4)
    assert data.pickup_utc.min() == pd.Timestamp("2024-01-01T07:02:00")
    gpd.GeoDataFrame(
        {"zone_id": cfg.study.zone_ids},
        geometry=[box(0, 0, 1, 1)] * len(cfg.study.zone_ids),
        crs=32618,
    ).to_parquet(zone_path(tmp_path))
    with database(cfg) as con:
        gold = aggregate(con, cfg)
    panel = load_panel(cfg)
    assert gold["pickups"] == 4 and gold["bins"] == 31 * 96
    assert gold["zero_cells"] == 2 * (len(cfg.study.zone_ids) - 1)
    assert panel[~panel.observed].pickups.isna().all()
    assert panel[panel.observed].pickups.max() == 3
    assert not panel.duplicated(["ts", "zone_id"]).any()


def test_nonexistent_quarantined(tmp_path: Path) -> None:
    summary = clean_month(Settings(home=tmp_path), "2024-03", write_rows(tmp_path, "03"))
    assert summary["rejected"]["unresolved_pickup_clock"] == 4
    assert summary["accepted"] == 1
