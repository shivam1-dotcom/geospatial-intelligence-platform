import numpy as np
import pytest

from geomind.anomalies.workload import Deviance, budget_cut, flags, paired, root_deviance, summarize


def test_tail_budget_excludes_an_entire_tie():
    p = np.array([0.03, 0.05, 0.03, 0.01, 0.04])
    mask = np.ones(len(p), dtype=bool)
    for n, expected in enumerate((0, 0.01, 0.01, 0.03, 0.04, 1)):
        c = budget_cut(p, mask, n)
        assert c == expected and ((p <= c) & mask).sum() <= n
    assert budget_cut(p, p > 0.01, 1) == 0
    assert budget_cut(p, p > 0.01, 2) == 0.03
    with pytest.raises(ValueError):
        budget_cut(p, mask, -1)


def test_conditioning_bands_and_single_cell_direction():
    x = np.repeat([0.5, 1.0, 5.0, 20.0], 110)
    z = x.copy()
    model = Deviance.fit(x, z)
    assert np.allclose(model.score(x, z), 1)
    assert np.allclose(model.score(10 * x, z), 1 / 111)
    assert root_deviance(np.array([0, 1]), np.array([2, 1])).tolist() == [2.0, 0.0]
    y = np.array([0, 20, 15])
    mu = np.array([10, 10, 15])
    assert flags(np.array([0.001, 0.001, 0.999]), y, mu, y - mu, 0.01).tolist() == [-1, 1, 0]
    assert not flags(np.array([0.001, 0.001, 0.999]), y, mu, y - mu, 0).any()
    with pytest.raises(ValueError):
        Deviance.fit(x[:100], z[:100])


def test_paired_cluster_difference_and_activity_totals():
    group = np.array([0, 0, 1, 1, 1, 2])
    a = np.ones(6, bool)
    b = np.zeros(6, bool)
    assert paired(a, b, group)["q025_q975"] == [1, 1]
    a[1] = False
    assert paired(a, b, group)["difference"] == pytest.approx(5 / 6)
    mask = np.zeros((31 * 96, 2), dtype=np.int8)
    mask[3 * 96, :] = [-1, 1]
    assert summarize(mask)["july_4"] == 2
    assert summarize(mask)["peak_day"] == 4
    with pytest.raises(ValueError):
        summarize(mask[1:])


def test_interpolation_respects_unequal_ties_without_breaking_order():
    pytest.importorskip("torch")
    from scripts.anomaly_workload import boundary, credit

    x = np.array([0.1, 0.3, 0.3, 0.3, 0.4, 0.7])
    limits = boundary(x, 2)
    assert (limits["strict"], limits["inclusive"]) == (1, 4)
    np.testing.assert_allclose(credit(x, limits), [1, 1 / 3, 1 / 3, 1 / 3, 0, 0])
    for n in range(1, len(x) + 1):
        assert credit(x, boundary(x, n)).sum() == pytest.approx(n)


def test_july_check_is_separate_and_tied_to_published_rows():
    from pathlib import Path

    from geomind.io import read_json, verify_bundle

    root = Path("data/sample/anomalies/later")
    m = verify_bundle(root, ("july.npz",))
    data = read_json(Path("reports/anomaly-july.json"))
    assert data["archive"] == m
    assert m["first"] == "2024-07-01T00:00:00-04:00" and m["steps"] == 31 * 96
    with np.load(root / "july.npz", allow_pickle=False) as a:
        assert int(a["observed"].sum()) == 3065128
        for key, v in m["workload"].items():
            assert v["reviews"] == int(np.count_nonzero(a["flag_" + key]))
            assert v["up"] + v["down"] == v["reviews"]
            assert v["july_4"] == v["by_day"][3]
    for rule in m["calibration"].values():
        assert rule["n"] <= rule["limit"]
    for check in ("primary", "broad"):
        assert data[check]["unchanged_replay"] == "exact decisions"
