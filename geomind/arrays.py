"""Reproducible NumPy archives for content-addressed research products."""

from collections.abc import Mapping
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import numpy as np

from geomind.io import staged


def write_npz(path: Path, arrays: Mapping[str, np.ndarray]) -> None:
    """Preserve array order and pin ZIP metadata to the original published encoding."""
    with staged(path) as working, ZipFile(working, "w") as archive:
        for name, values in arrays.items():
            if not name.isidentifier():
                raise ValueError("Expected a simple array name")
            # NumPy's default creator system byte differs on Linux and Windows.
            # Use the DOS/Windows marker of the original artifacts on every host.
            info = ZipInfo(name + ".npy")
            info.create_system = 0
            info.compress_type = ZIP_DEFLATED
            with archive.open(info, "w", force_zip64=True) as stream:
                np.lib.format.write_array(stream, values, allow_pickle=False)
