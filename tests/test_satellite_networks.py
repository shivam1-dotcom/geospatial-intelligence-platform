import numpy as np
import pytest

if (
    pytest.importorskip("rasterio")
    and pytest.importorskip("torch")
    and pytest.importorskip("safetensors")
):
    import torch
    from safetensors.torch import save_file

    from geomind.satellite.grid import FEATURES
    from geomind.satellite.split import Normalizer
    from geomind.satellite.train import load_network, loss, normalize, transform_pair
    from geomind.satellite.vision import MODEL_NAMES, create


def test_augmentations_preserve_relative_coordinates():
    a = np.arange(64).reshape(8, 8)
    x = np.stack([a, a + 1, a + 15])
    for angle in range(4):
        for reflect in (False, True):
            z, b = transform_pair(x, a, angle, reflect)
            np.testing.assert_array_equal(z[0], b)
            np.testing.assert_array_equal(z[1], b + 1)
            np.testing.assert_array_equal(z[2], b + 15)


@pytest.mark.parametrize("name", MODEL_NAMES)
def test_patches_gradients_ignored_pixels_and_saved_weights(name, tmp_path):
    torch.set_num_threads(1)
    torch.manual_seed(31)
    n = len(FEATURES)
    pair = name == "siamese"
    channels = n * 2 if pair else n
    classes = 2 if pair else 3
    x = torch.rand(2, channels, 64, 64)
    net = create(name, n)
    logits = net(x)
    assert tuple(logits.shape) == (2, classes, 64, 64)
    target = torch.randint(0, classes, (2, 64, 64))
    target[:, :2, :] = -1
    logits.retain_grad()
    error = loss(logits, target, torch.ones(classes), pair)
    error.backward()
    assert torch.isfinite(error)
    assert logits.grad[:, :, :2, :].count_nonzero() == 0
    assert all(p.grad is not None and torch.isfinite(p.grad).all() for p in net.parameters())
    f = tmp_path / "weights.safetensors"
    save_file(net.state_dict(), str(f))
    normalizer = Normalizer(tuple([0.0] * n), tuple([1.0] * n))
    loaded = load_network(name, normalizer, f)
    raw = (x.numpy() * 10000).astype("int16")
    net.eval()
    z = torch.from_numpy(normalize(normalizer, raw, pair))
    with torch.inference_mode():
        np.testing.assert_allclose(loaded.predict(raw), net(z).softmax(1).numpy(), atol=1e-6)
        if pair:
            torch.testing.assert_close(
                net(z), net(torch.cat([z[:, n:], z[:, :n]], 1)), atol=1e-6, rtol=1e-6
            )
            with pytest.raises(ValueError):
                net(z[:, :n])
