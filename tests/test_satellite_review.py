import numpy as np
import pytest

if pytest.importorskip("rasterio"):
    from geomind.satellite.study import COVER, components, flags, select, statistics


def test_masks_and_direction_of_review_rule():
    cover = np.ones((2, 8, 8), dtype=np.uint8) * 2
    source = np.ones_like(cover)
    scores = np.zeros((8, 8), dtype="float32")
    source[1, 0, 0] = 0
    cover[1, 1, 0] = 3
    scores[2, 0] = 0.75
    cover[0, 3, 0] = 3
    scores[3, 0] = 0.75
    cover[1, 3:5, 3:6] = 3
    scores[3:5, 3:6] = 0.8
    source[0, 3, 3] = 2
    cells, clusters = flags(cover, source, scores, 0.7)
    assert cells[:4, 0].tolist() == [0, 2, 3, 4]
    assert cells[3, 3] == 4 and cells[4, 4] == 5
    assert len(clusters) == 1 and clusters[0]["cells"] == 5 and clusters[0]["ha"] == 0.2
    assert -75 < clusters[0]["point"][0] < -73
    assert cells[7, 7] == 1
    assert components(np.eye(3, dtype=bool))[1] == []


def test_common_area_and_gross_transitions():
    data = np.array([[[2, 2, 3, 3], [0, 1, 1, 1]], [[3, 3, 3, 1], [3, 0, 1, 1]]], dtype="uint8")
    result = statistics(data)
    assert result["common_cells"] == 6
    assert result["transition_cells"] == [[2, 0, 0], [0, 0, 2], [1, 0, 1]]
    assert result["gross_to_built_km2"] == 0.0008
    assert result["gross_from_built_km2"] == result["net_built_km2"] == 0.0004


def test_model_choice_cannot_use_test_metric():
    items = {
        k: {"validation": {"pooled": {"mean_iou": i * 0.1}}, "test": {"mean_iou": 1.0 - i * 0.05}}
        for i, k in enumerate(COVER)
    }
    items["random_forest"]["validation_iou"] = 0.2
    key, scores = select(items)
    assert key == COVER[-1] and scores[key] == pytest.approx(0.3)
    items["random_forest"]["validation_iou"] = np.nan
    with pytest.raises(ValueError, match="Missing validation"):
        select(items)
