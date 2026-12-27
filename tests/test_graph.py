from datetime import timedelta
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
from shapely.geometry import box

from geomind.config import Settings
from geomind.research.graph import assemble, cutoff, flow_records, normalize, read, regime


def test_topk_and_direction() -> None:
    # Zone 19 receives trips from two origins and sends only to 23.
    zones = gpd.GeoDataFrame(
        {"zone_id": [11, 19, 23]},
        geometry=[box(i * 100, 0, i * 100 + 100, 100) for i in range(3)],
        crs=32618,
    )
    flows = pd.DataFrame(
        {
            "origin": [11, 23, 19, 23],
            "destination": [19, 19, 23, 99],
            "trips": [10, 30, 6, 900],
            "band": [0, 7, 4, 0],
        }
    )
    graph = assemble(zones, flows)
    np.testing.assert_allclose(graph.outbound[1], [0, 0, 1])
    np.testing.assert_allclose(graph.inbound[1], [0.25, 0, 0.75])
    np.testing.assert_allclose(graph.periodic[7, 1], [0, 0, 1])
    np.testing.assert_allclose(graph.queen[1], [0.5, 0, 0.5])
    np.testing.assert_allclose(graph.distance[0], [0, 2 / 3, 1 / 3], rtol=1e-4)
    np.testing.assert_allclose(normalize(graph.inbound, 1)[1], [0, 0, 1])
    assert graph.inbound[0].sum() == 0
    with pytest.raises(ValueError):
        normalize(np.array([[0, -1], [1, 0]]))
    with pytest.raises(ValueError):
        normalize(np.zeros((4, 2)))


def test_completion_embargo_and_dst_band(tmp_path: Path) -> None:
    cfg = Settings(home=tmp_path, profile="full")
    cfg.init()
    end = cutoff(cfg)
    assert end.isoformat() == "2024-05-01T03:45:00"
    path = tmp_path / "flows.parquet"
    ts = pd.Timestamp("2024-03-10T07:00Z").tz_localize(None)
    pd.DataFrame(
        {
            "pickup_utc": [end - timedelta(hours=1)] * 4 + [ts],
            "dropoff_utc": [
                end,
                end + timedelta(days=1),
                end - timedelta(seconds=1),
                None,
                ts + timedelta(minutes=10),
            ],
            "origin": [7] * 5,
            "destination": [8, 9, 12, 14, 19],
        }
    ).to_parquet(path)
    result = flow_records(cfg, [path])
    assert result.destination.tolist() == [12, 19]
    assert result.band.tolist() == [3, 4]
    indices = pd.to_datetime([end - timedelta(hours=1), ts], utc=True)
    assert regime(indices).tolist() == result.band.tolist()
    assert result.last_dropoff.max() < end
    with pytest.raises(ValueError):
        regime(indices.tz_localize(None))


@pytest.mark.real
@pytest.mark.skipif(
    not Path("data/graphs/full/graph.json").exists(), reason="Full graph not prepared"
)
def test_saved_graph_and_nodes() -> None:
    graph, info = read(Settings(profile="full"))
    assert len(graph.ids) == 263
    assert info["partitions"] == [f"2024-{i:02}" for i in range(1, 5)]
    assert info["last_dropoff"] < info["cutoff_utc_exclusive"]
    assert graph.describe() == info["relations"]
