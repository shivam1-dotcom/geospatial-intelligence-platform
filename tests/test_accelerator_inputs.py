from pathlib import Path

import numpy as np
import pytest

from pipelines.gpu.observe import Monitor, Telemetry, hardware
from pipelines.gpu.sources import FEATURES, History, array_hash, prepare, verify


def test_accelerator_host_memory_and_hashes(tmp_path):
    info = hardware()
    assert info["ram_bytes"] > 0 and info["packages"]["numpy"]
    monitor = Telemetry()
    with Monitor(monitor) as m:
        a = np.arange(10000)
    monitor.close()
    assert m.result()["observations"] >= 2 and m.result()["rss_peak"] > 0
    assert array_hash(a) != array_hash(a.reshape(100, 100))
    with pytest.raises(TypeError):
        array_hash(a.astype("object"))
    (tmp_path / "input").write_text("x")
    with pytest.raises(ValueError, match="Changed"):
        verify(tmp_path, {"files": {"input": "wrong"}}, "input")


def test_temporal_gap_and_frozen_training_support():
    history = History(Path("data/sample/nyc"))
    t = np.array([history.meta["test_start"]])
    z = np.array([0])
    coords = np.zeros((history.pickups.shape[1], 2))
    x, y = history.features(t, z, coords)
    assert x.shape == (1, len(FEATURES))
    history.pickups[t[0] - 1 :, 0] += 7
    history.arrivals[t[0] - 1 :, 0] += 11
    updated, truth = history.features(t, z, coords)
    np.testing.assert_array_equal(x, updated)
    assert truth[0] == y[0] + 7
    with pytest.raises(ValueError):
        history.features(t * 0, z, coords)
    x, y, q, r = history.training(8192).arrays
    np.testing.assert_allclose(x.mean(axis=0), 0, atol=1e-10)
    assert np.isfinite(q).all() and len(q) == len(r) == 32768
    assert len(y) == 8192


def test_spatial_inputs_and_group_keys_are_real_and_repeatable():
    a = prepare("nearest", 128)
    n, sites = a.arrays
    assert n.shape == (128, 2) and sites.shape == (40, 2)
    assert 40 < np.degrees(n[:, 0]).mean() < 41
    assert -75 < np.degrees(n[:, 1]).mean() < -73
    assert prepare("nearest", 128).digest() == a.digest()
    assert prepare("group", 512).arrays[0].max() // 512 <= 182
    with pytest.raises(ValueError):
        prepare("trailing", 3)
