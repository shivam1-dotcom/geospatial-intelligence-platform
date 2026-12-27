import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
from shapely.geometry import box

from geomind.config import NY, STUDIES
from geomind.lake.panel import Panel


@pytest.fixture
def panel() -> Panel:
    study = STUDIES["dev"].model_copy(update={"zone_ids": (7, 13, 41, 43)})
    ids = study.zone_ids
    times = pd.date_range(study.start, study.end, tz=NY, freq="15min", inclusive="left")
    zones = gpd.GeoDataFrame(
        {
            "zone_id": ids,
            "area_km2": [1.0] * len(ids),
            "borough": ["X"] * len(ids),
            "x_m": np.arange(len(ids)) * 1000.0,
            "y_m": [0.0] * len(ids),
        },
        geometry=[box(i, 0, i + 1, 1) for i in range(len(ids))],
        crs=32618,
    )
    values = (
        np.random.default_rng(1)
        .poisson(np.array([0.0, 1.0, 4.0, 6.0]), size=(len(times), len(ids)))
        .astype("float32")
    )
    return Panel(times, zones, values, values.copy(), study, "toy")
