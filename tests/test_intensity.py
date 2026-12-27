import base64
import io
from math import pi

import numpy as np
import pytest
from PIL import Image

from geomind.geospatial.intensity import DISPLAY, STEP, TO_DISPLAY, WIDTHS, density, mesh, render

NY = (-74.266, 40.482, -73.695, 40.925)
SITE = (-73.938, 40.812)


@pytest.mark.parametrize("width", WIDTHS)
def test_projected_density_mass_peak_and_display_transform(width):
    grid = mesh(NY)
    points = np.array([SITE, SITE])
    z = density(points, grid, width)
    assert z.min() >= 0
    assert z.sum() * (STEP / 1000) ** 2 == pytest.approx(2, rel=1e-9)
    assert z.max() == pytest.approx(2 / (2 * pi * (width / 1000) ** 2), rel=0.001)
    data = render(points, NY, width, "Test attribution")
    image = Image.open(io.BytesIO(base64.b64decode(data["png"], validate=True)))
    assert image.mode == "RGBA"
    assert image.size == (DISPLAY, DISPLAY)
    assert image.info["Source"] == "Test attribution"
    alpha = np.array(image)[:, :, 3]
    row, col = np.unravel_index(alpha.argmax(), alpha.shape)
    west, south, east, north = TO_DISPLAY.transform_bounds(*NY)
    x, y = TO_DISPLAY.transform(*SITE)
    assert col + 0.5 == pytest.approx(DISPLAY * (x - west) / (east - west), abs=2)
    assert row + 0.5 == pytest.approx(DISPLAY * (north - y) / (north - south), abs=2)
    assert alpha[0, 0] == 0
    assert data["levels"][-1]["value"] == data["peak_per_km2"]


def test_boundaries_empty_and_invalid():
    grid = mesh(NY)
    xy = np.array([NY[:2], NY[2:]])
    assert density(xy, grid, 1000).sum() * (STEP / 1000) ** 2 == pytest.approx(2)
    assert render(np.zeros((0, 2)), NY, 250, "Test")["png"] is None
    with pytest.raises(ValueError, match="grid budget"):
        mesh((-75, 39.5, -73, 41.8))
    with pytest.raises(ValueError, match="bounding box"):
        mesh((-74, 41, -74.1, 42))
    with pytest.raises(ValueError, match="smoothing"):
        density(xy, grid, 0)
    with pytest.raises(ValueError, match="finite"):
        density(np.array([[np.nan, 0]]), grid, 250)
    with pytest.raises(ValueError, match="outside"):
        density(np.array([[-73.0, 41.0]]), grid, 500)
