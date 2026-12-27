import numpy as np
import pytest

torch = pytest.importorskip("torch")
pytest.importorskip("safetensors")

from geomind.anomalies.detectors import Detectors, run, train  # noqa: E402
from geomind.anomalies.ranks import METHODS  # noqa: E402
from geomind.anomalies.signals import WEEK, Season, Signals  # noqa: E402


@pytest.fixture(scope="module")
def signals():
    rng = np.random.default_rng(11)
    y = rng.poisson(4, (3500, 5)).astype("f")
    k = np.arange(len(y)) % WEEK
    season = Season.fit(y[: 2 * WEEK], k[: 2 * WEEK])
    return Signals.build(y, k, season, (1 - np.eye(5)) / 4)


def test_all_methods_save_restore_block_independent(signals, tmp_path):
    torch.set_num_threads(1)
    cfg = {"epochs": 2, "trees": 14, "sample": 1024, "svm_sample": 256, "lof_sample": 256}
    d, t = train(signals, 2 * WEEK, 2500, tmp_path, {"name": "test"}, cfg)
    assert t["restored_rows"] == 128
    assert t["training_examples"] == 1024
    with np.load(tmp_path / "features.npz", allow_pickle=False) as features:
        assert features["t"].min() >= 2 * WEEK and features["t"].max() < 2500
    scores = run(signals, d, 2500, 2540, 100)
    loaded = Detectors.restore(tmp_path)
    more = run(signals, loaded, 2500, 2540, 37)
    assert more.shape == (40, 5, 9) and set(METHODS) == {
        "z",
        "mad",
        "cusum",
        "spatial",
        "isolation",
        "lof",
        "svm",
        "dense",
        "lstm",
    }
    np.testing.assert_allclose(scores, more, rtol=5e-6, atol=1.0e-6)
    assert not d.lstm.training and not d.dense.training
    assert np.all(scores.std((0, 1)) > 0)
    np.testing.assert_allclose(scores[:, :, 0], abs(signals.z[2500:2540]))
    with (tmp_path / "lstm.safetensors").open("ab") as out:
        out.write(b"changed")
    with pytest.raises(ValueError, match="Integrity"):
        Detectors.restore(tmp_path)
    with pytest.raises(ValueError):
        run(signals, d, 0, 5000)
    with pytest.raises(ValueError):
        train(signals, 3, 500, tmp_path, {}, cfg)
