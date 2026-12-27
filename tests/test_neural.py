from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from geomind.lake.panel import Panel
from geomind.research.graph import assemble
from geomind.research.windows import Windows


def test_encoder_label_and_embargo(panel: Panel) -> None:
    windows = Windows(panel)
    t = np.array([2200])
    batch = windows.inputs(t)
    assert batch.history.shape == (1, 4, 8, 4)
    assert batch.context.shape == (1, 4, windows.width)
    newer = panel.counts.copy()
    newer[2199:] = 400
    arrivals = panel.arrivals.copy()
    arrivals[2199:] = 888
    changed = Windows(replace(panel, counts=newer, arrivals=arrivals))
    actual = changed.inputs(t)
    for field in vars(batch):
        np.testing.assert_array_equal(getattr(batch, field), getattr(actual, field))
    assert not np.array_equal(windows.labels(t), changed.labels(t))
    assert np.array_equal(windows.labels(t)[0, :, 2], panel.counts[2200:2204].sum(0))
    assert np.allclose(np.expm1(batch.history[0, :, -1, 0]), panel.counts[2198])
    splits = [windows.times(s) for s in ("train", "validation", "calibration", "test")]
    assert all(splits[i][-1] + 5 <= splits[i + 1][0] for i in range(3))
    with pytest.raises(ValueError):
        windows.inputs(np.array([10]))


@pytest.mark.optional
def test_all_neural_architectures_and_roundtrip(panel: Panel, tmp_path: Path) -> None:
    torch = pytest.importorskip("torch")
    pytest.importorskip("torch_geometric")
    from safetensors.torch import load_file, save_file

    from geomind.research.neural import ARCHITECTURES, Forecaster

    torch.manual_seed(42)
    torch.set_num_threads(1)
    graph = assemble(
        panel.zones,
        pd.DataFrame(
            {"origin": [7, 13], "destination": [13, 41], "band": [1, 4], "trips": [10, 4]}
        ),
    )
    windows = Windows(panel)
    issues = np.array([1600, 2200, 2501])
    x = windows.inputs(issues)
    inputs = [torch.from_numpy(a) for a in (x.history, x.context, x.prior, x.band)]
    for arch in ARCHITECTURES:
        net = Forecaster(arch, graph, windows.width, width=8)
        output = net(*inputs)
        assert output.shape == (3, 4, 3) and torch.all(output >= 0) and torch.isfinite(output).all()
        loss = (output - torch.from_numpy(windows.labels(issues))).abs().mean()
        loss.backward()
        assert net.output.weight.grad.abs().sum() > 0
        torch.optim.Adam(net.parameters(), lr=0.001).step()
        path = tmp_path / (arch + ".safetensors")
        save_file(net.state_dict(), str(path))
        clone = Forecaster(arch, graph, windows.width, width=8)
        clone.load_state_dict(load_file(str(path)))
        torch.testing.assert_close(net.eval()(*inputs), clone.eval()(*inputs))
        if arch == "stgcn":
            isolated = Forecaster(arch, graph, windows.width, width=8, connected=False)
            isolated.load_state_dict(net.state_dict())
            perturbed = inputs[0].clone()
            perturbed[:, 0] += 10
            before = isolated.eval()(*inputs)
            after = isolated(perturbed, *inputs[1:])
            torch.testing.assert_close(before[:, 1:], after[:, 1:])
            assert not torch.allclose(net(*inputs)[:, 1:], net(perturbed, *inputs[1:])[:, 1:])


@pytest.mark.real
@pytest.mark.optional
@pytest.mark.skipif(
    not Path("data/graphs/dev/graph.json").exists(), reason="Build the dev graph first"
)
def test_train_tiny_study_and_restore(tmp_path: Path) -> None:
    pytest.importorskip("torch")
    pytest.importorskip("torch_geometric")
    import shutil

    from geomind.config import Settings
    from geomind.geospatial.zones import zone_path
    from geomind.research.train import Options, predict, restore, train

    cfg = Settings(home=tmp_path, profile="dev", threads=1)
    cfg.init()
    shutil.copytree("data/gold/dev", cfg.gold)
    shutil.copytree("data/graphs/dev", tmp_path / "graphs/dev")
    shutil.copyfile(zone_path(Path("data")), zone_path(tmp_path))
    opt = Options(epochs=2, width=4, max_times=24)
    result = train(cfg, opt)
    folder = tmp_path / "research/dev" / result["id"]
    assert train(cfg, opt) == result
    net, windows, options = restore(cfg, folder)
    with np.load(folder / "predictions.npz", allow_pickle=False) as saved:
        x = saved["t"][:16]
        assert x.min() >= windows.p.offset(windows.p.study.test)
        np.testing.assert_allclose(
            predict(net, windows, x, options), saved["prediction"][:16], rtol=1e-6
        )
    assert result["horizons"]["60"]["test"]["n"] == len(windows.times("test")) * 58
    assert result["learning"]["selected_epoch"] in (1, 2)
    (folder / "weights.safetensors").write_bytes(b"invalid")
    with pytest.raises(ValueError, match="differs"):
        restore(cfg, folder)
