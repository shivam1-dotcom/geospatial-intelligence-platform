from pathlib import Path

import numpy as np
import pytest

from pipelines.gpu.compare import compare, quality
from pipelines.gpu.kernels import Kernel, nearest, trailing
from pipelines.gpu.observe import Telemetry
from pipelines.gpu.sources import Inputs, prepare
from pipelines.gpu.trial import measure


def test_int64_rollup_matches_small_explicit_windows():
    values = np.asarray([[20000, 1], [30000, 0], [4000, 8], [11000, 12], [5000, 4]], dtype="int16")
    actual = trailing(np, values)
    np.testing.assert_array_equal(actual, [[65000, 21], [50000, 24]])
    assert actual.dtype == np.int64
    source = Inputs("fixture", (np.array([4, 1, 4]), np.array([1, 0, 20]), np.array([5, 6, 7])), 3)
    result = Kernel("group", "pandas").execute(source)
    np.testing.assert_array_equal(result.output, [[1, 0, 6], [4, 21, 12]])
    assert all(n >= 0 for n in result.timings.values())
    assert not quality("group", result.output, result.output + 1)["passed"]


def test_geographic_index_checks_at_antimeridian_and_identity():
    points = np.radians(np.array([[0, -179.99], [0, 1], [47, 0]], dtype=float))
    sites = np.radians(np.array([[0, 179.99], [0, 1], [45, 0]], dtype=float))
    result = nearest(np, points, sites, 1)
    np.testing.assert_array_equal(result[:, 0], [0, 1, 2])
    assert abs(result[0, 1] - 2223.9) < 0.1 and result[1, 1] == 0
    assert quality("nearest", result, nearest(np, points, sites, 9))["passed"]
    with pytest.raises(ValueError):
        nearest(np, points, sites, 0)


def test_mismatched_or_corrupt_experiment_never_reports_speed(tmp_path: Path):
    data = prepare("nearest", 512)
    nv = Telemetry()
    try:
        a, b = [
            measure(Kernel("nearest", engine), data, tmp_path, nv, 2)
            | {"spec": "same", "host": "test"}
            for engine in ("numpy", "balltree")
        ]
    finally:
        nv.close()
    assert compare("nearest", a, b, tmp_path)["eligible"]
    for other in (b | {"stable": False}, b | {"input": "changed"}, b | {"host": "another"}):
        report = compare("nearest", a, other, tmp_path)
        assert not report["eligible"] and "median_ratio" not in report
    with pytest.raises(ValueError, match="Corrupt"):
        compare("nearest", a, b | {"digest": "changed"}, tmp_path)


def test_model_checks_require_both_delta_and_predictive_agreement():
    y = np.array([2.0, 5.0])
    a = np.array([1.0, 6.0])
    assert quality("ridge", a, a + 0.0005, y)["passed"]
    assert not quality("ridge", a, a + 0.002, y)["passed"]
    assert quality("boost", a, a + 0.15, y)["passed"]
    assert not quality("boost", a, a + np.array([-0.04, 0.04]), y)["passed"]
    assert not quality("mlp", a, np.array([3.0, 4.0]), y)["passed"]
    assert not quality("mlp", a, a * np.nan, y)["passed"]
    assert not quality("mlp", a, a[1:], y)["passed"]
    with pytest.raises(ValueError):
        quality("mlp", a, a)
