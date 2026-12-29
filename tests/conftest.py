from pathlib import Path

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


@pytest.fixture
def streets(tmp_path):
    """Small directed fixture with a bend, an access barrier and two types of turn rules."""
    import gzip
    import json

    from geomind.ingestion.osm import SHA256
    from geomind.io import checksum, write_json
    from geomind.transport.network import Network, build

    pts = [(0, 0), (2, 0), (4, 0), (0, 2), (2, 2), (4, 2), (1, 1), (6, 2), (4, 4), (8, 2)]

    def point(i):
        x, y = pts[i]
        return [i, -739900000 + x * 5000, 407500000 + y * 5000]

    with gzip.open(tmp_path / "ways.jsonl.gz", "wt") as file:
        for k, kind, v, dir_, indices in [
            (11, "primary", 10, 0, [0, 6, 1]),
            (12, "primary", 10, 0, [1, 2]),
            (13, "residential", 32, 0, [0, 3]),
            (14, "motorway", 72, 1, [3, 4, 5]),
            (15, "residential", 32, 0, [5, 2]),
            (16, "primary", 28, 0, [1, 4]),
            (17, "service", 12, -1, [7, 5]),
            (18, "primary", 40, 0, [5, 8]),
            (19, "primary", 35, 0, [7, 9]),
        ]:
            file.write(
                json.dumps([k, kind, dir_, v, "Street " + str(k), [point(i) for i in indices]])
                + "\n"
            )
    (tmp_path / "controls.jsonl").write_text(
        '[ "turn",11,1,16,"no_left_turn"]\n["turn",14,5,15,"only_right_turn"]\n["barrier",8]\n'
    )
    write_json(
        tmp_path / "extract.json",
        {
            "source": SHA256,
            "files": {k: checksum(tmp_path / k) for k in ("ways.jsonl.gz", "controls.jsonl")},
        },
    )
    build(tmp_path, tmp_path)
    return Network(tmp_path)


def pytest_addoption(parser):
    parser.addoption(
        "--verification-inputs",
        type=Path,
        metavar="DIR",
        help="Use the verified portable study prepared by scripts.ci_inputs",
    )


@pytest.fixture(scope="session")
def verification_inputs(pytestconfig) -> Path | None:
    root = pytestconfig.getoption("--verification-inputs")
    if root is not None and not (root / "receipts.json").is_file():
        pytest.fail("Prepare verification inputs before running the portable study")
    return root
