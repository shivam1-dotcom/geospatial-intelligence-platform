import numpy as np
import pytest

from geomind.traffic.features import Panel, clock_key, design, lag, pooled, typical
from geomind.traffic.scoring import conformal, evaluate


def demo():
    rng = np.random.default_rng(42)
    seconds = rng.uniform(30, 400, (12 * 96, 4)).astype("f")
    seconds[810, 2] = np.nan
    w = np.array([[0, 0, 0.5, 0.5], [0, 0, 0, 0], [1, 0, 0, 0], [1, 0, 0, 0]], dtype="f")
    return Panel(seconds, 3000 / seconds, np.isfinite(seconds).astype("uint16"), w)


def test_design_before_issue():
    p = demo()
    d = design(p)
    start = 861
    p.seconds[start:] *= 2
    p.speed[start:] /= 2
    after = design(p)
    np.testing.assert_equal(d.tabular[: start + 1], after.tabular[: start + 1])
    np.testing.assert_equal(d.temporal[: start + 1], after.temporal[: start + 1])
    assert not np.allclose(d.tabular[start + 1], after.tabular[start + 1])
    assert not d.valid[:672].any() and not d.valid[810:812, 2].any()
    assert d.valid[812, 2]
    assert not lag(p.seconds)[0].any()
    with pytest.raises(ValueError):
        lag(p.speed, 0)
    np.testing.assert_allclose(
        after.restore(after.target(p))[after.valid], p.seconds[after.valid], rtol=1e-6
    )
    with pytest.raises(ValueError):
        d.restore(np.array([0]))
    with pytest.raises(ValueError):
        Panel(p.seconds, p.speed, np.ones_like(p.n), p.matrix)


def test_clock_and_neighbour_availability():
    p = demo()
    near, mass = pooled(p.speed, p.n > 0, p.matrix)
    assert not mass[:, 1].any() and mass[810, 0] == 0.5
    assert near[810, 0] == p.speed[810, 3] and near[810, 1] == 0
    key = clock_key(12 * 96)
    assert key[0] == 0 and key[3 * 96] == 96
    med, deviation = typical(p.speed, 8 * 96)
    p.speed[8 * 96 :] = 99
    np.testing.assert_equal(typical(p.speed, 8 * 96), (med, deviation))
    assert med.shape == (192, 4)
    with pytest.raises(ValueError):
        typical(p.speed, 30)


def test_calibration_and_paired_dates():
    p = demo()
    valid = design(p).valid
    pred = np.nan_to_num(p.seconds, nan=50) + 3
    first, day, width = evaluate(p.seconds, pred, valid, 8 * 96, 10 * 96)
    assert first["n"] == 2 * 96 * 4 and len(day.dates) == 2
    assert first["mae_seconds"] == pytest.approx(3, abs=1e-5)
    np.testing.assert_allclose(width, 3, atol=1e-4)
    pred[10 * 96 :] += 100
    second, _, unchanged = evaluate(p.seconds, pred, valid, 8 * 96, 10 * 96)
    np.testing.assert_equal(unchanged, width)
    assert second["coverage_90"] == 0
    with pytest.raises(ValueError):
        conformal(p.seconds[:5], pred[:5], valid[:5])
    pred[-1] = 0
    with pytest.raises(ValueError):
        evaluate(p.seconds, pred, valid, 8 * 96, 10 * 96)


@pytest.mark.optional
def test_graph_fit_replays_previous_windows(tmp_path):
    torch = pytest.importorskip("torch")
    pytest.importorskip("safetensors")
    from safetensors.torch import load_file

    from geomind.traffic.neural import LinkNet, inputs, predict, train

    p = demo()
    d = design(p)
    x = inputs(d.temporal)
    assert torch.equal(x[862, -1], torch.from_numpy(d.temporal[862]))
    assert torch.equal(x[862, 0], torch.from_numpy(d.temporal[855]))
    for graph in (False, True):
        path = tmp_path / "model.safetensors"
        pred, meta = train(p, d, graph, path, epochs=1, cut=9 * 96)
        model = LinkNet(p.matrix, graph)
        model.load_state_dict(load_file(str(path)))
        np.testing.assert_allclose(pred, d.restore(predict(model, x)))
        assert meta["epochs"] == 1 and np.isfinite(pred).all()
