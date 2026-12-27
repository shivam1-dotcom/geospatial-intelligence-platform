from itertools import combinations

import numpy as np
import pytest

if pytest.importorskip("rasterio"):
    from sklearn.ensemble import RandomForestClassifier

    from geomind.satellite.forest import Portable, pack
    from geomind.satellite.grid import FEATURES, NA, H
    from geomind.satellite.infer import assess, change_arrays, sliding, starts
    from geomind.satellite.metrics import confusion, metrics, threshold_on_validation
    from geomind.satellite.split import (
        AREAS,
        CORE,
        GAP,
        Normalizer,
        Tile,
        change_label,
        groups,
        split_mask,
    )


def test_temporal_pairs_share_geographical_cores():
    mask = split_mask()
    assert (mask == 1).sum() == CORE**2 * 8
    assert (mask == 2).sum() == (mask == 3).sum() == CORE**2 * 4
    assert mask.shape == (H, H)
    for a, b in combinations(AREAS, 2):
        assert max(abs(a.x - b.x), abs(a.y - b.y)) - CORE >= 2 * GAP
    assert len({s.name for s in AREAS}) == 16
    with pytest.raises(ValueError):
        groups("other")
    first = np.array([[1, 0, 2], [3, 2, 1]])
    second = np.array([[1, 1, 3], [2, 0, 3]])
    assert change_label(np.stack((first, second))).tolist() == [[1, 0, 2], [2, 0, 2]]


def dummy(name):
    raw = np.full((2, len(FEATURES), 8, 8), 1000, dtype="int16")
    raw[:, :, :, 0] = NA
    raw[0, :, :, 1] = 1300
    labels = np.ones((2, 8, 8), dtype="uint8")
    labels[:, :, 0] = 0
    return Tile(name, raw, labels, (labels > 0).astype("uint8"))


def test_scaling_excludes_validation_and_missing_values():
    tiles = [dummy(a.name) for a in groups("train")]
    n = Normalizer.fit(tiles)
    np.testing.assert_allclose(n.mean, 0.1 + 0.03 / 14)
    z = n.apply(tiles[0].raw)
    assert (z[:, :, :, 0] == 0).all()
    assert np.isclose(z[:, :, :, 1:].mean(), 0, atol=1e-6)
    assert np.isclose(z[:, :, :, 1:].std(), 1)
    with pytest.raises(ValueError):
        Normalizer.fit([*tiles[:-1], dummy(groups("test")[0].name)])
    with pytest.raises(ValueError):
        n.apply(z[:, :3])


def test_complete_overlap_add_irregular_size():
    q = np.random.default_rng(42).random((1, 95, 157), dtype=np.float32)

    def classifier(a):
        return np.concatenate([a, 1 - a], axis=1)

    out = sliding(q, classifier, 2, size=17, stride=11, batch=7)
    np.testing.assert_allclose(out[0], q[0], atol=1e-6)
    np.testing.assert_allclose(out[1], 1 - q[0], atol=1e-6)
    assert starts(64, 64, 32) == [0]
    with pytest.raises(ValueError):
        starts(80, 40, 41)
    with pytest.raises(ValueError):
        sliding(q, lambda x: x, 2)
    with pytest.raises(ValueError):
        sliding(q, lambda x: classifier(x) * 2, 2)


def test_confusion_undefined_classes_and_threshold_selection():
    true = np.array([[1, 2, 1], [0, 2, 0]])
    pred = np.array([[1, 1, 1], [2, 2, 0]])
    m = confusion(true, pred)
    np.testing.assert_array_equal(m, [[2, 0, 0], [1, 1, 0], [0, 0, 0]])
    r = metrics(m)
    assert r["n"] == 4 and r["accuracy"] == 0.75
    assert r["mean_iou"] == pytest.approx((2 / 3 + 0.5) / 2)
    assert r["classes"]["built"]["iou"] is None
    assert r["classes"]["vegetation"]["dice"] == pytest.approx(2 / 3)
    with pytest.raises(ValueError):
        confusion(true, pred * 0)
    with pytest.raises(ValueError):
        metrics(m * 0)
    scores = np.array([[0.1, 0.8, 0.3], [1.0, 0.875, 0.0]], dtype="float32")
    cut, s = threshold_on_validation(true, scores)
    assert cut == pytest.approx(0.8)
    assert s["classes"]["changed"]["f1"] == 1
    with pytest.raises(ValueError):
        threshold_on_validation(true, np.full_like(scores, np.nan))


def test_heldout_patches_kept_independent():
    data = [dummy("1B"), dummy("3A")]

    def stable(x):
        out = np.zeros((3, *x.shape[-2:]), dtype="float32")
        out[0] = 1
        return out

    report = assess(data, stable)
    assert report["pooled"]["n"] == 2 * 2 * 8 * 7 and report["pooled"]["accuracy"] == 1
    assert set(report["blocks"]) == {"1B", "3A"}
    assert report["post_classification_change"]["n"] == 2 * 8 * 7
    y, z = change_arrays(data, stable)
    assert not z.any() and not (y == 2).any()


def test_tree_array_roundtrip_and_invalid_child(tmp_path):
    rng = np.random.default_rng(42)
    x = rng.normal(size=(1000, len(FEATURES))).astype("float32")
    y = np.argmax(x[:, :3], axis=1) + 1
    clf = RandomForestClassifier(n_estimators=13, max_depth=7, random_state=42).fit(x, y)
    f = tmp_path / "small.npz"
    pack(clf, f)
    n = Normalizer(tuple([0.0] * len(FEATURES)), tuple([1.0] * len(FEATURES)))
    p = Portable(f, n)
    np.testing.assert_allclose(p.evaluate(x), clf.predict_proba(x), atol=1e-10)
    with np.load(f, allow_pickle=False) as d:
        obj = dict(d.items())
    obj["edges"][0, 0] = 0
    np.savez(f, **obj)
    with pytest.raises(ValueError, match="nodes"):
        Portable(f, n)
