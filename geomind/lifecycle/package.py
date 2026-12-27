"""Immutable LightGBM packages. Only locally built, verified native boosters are loaded."""

import hashlib
import platform
import re
import tempfile
import time
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
import psutil
from threadpoolctl import threadpool_limits

from geomind.forecasting.features import Features
from geomind.forecasting.metrics import EDGES
from geomind.forecasting.models import fit_lightgbm
from geomind.forecasting.train import revision
from geomind.io import read_json, write_json
from geomind.lifecycle.gates import contract, digest, gates, validate

if TYPE_CHECKING:
    from lightgbm import Booster


def location(home: Path, identifier: str) -> Path:
    if not re.fullmatch("[a-f0-9]{64}", identifier):
        raise ValueError("Invalid release ID")
    path = home / "packages" / identifier
    if path.is_symlink() or not path.resolve().is_relative_to(home.resolve()):
        raise ValueError("Invalid package path")
    return path


def load_package(home: Path, identifier: str) -> tuple[dict, "Booster"]:
    from lightgbm import Booster

    folder = location(home, identifier)
    if any((folder / name).is_symlink() for name in ("model.txt", "card.json")):
        raise ValueError("Invalid release member")
    card = read_json(folder / "card.json")
    raw = (folder / "model.txt").read_bytes()
    if digest(card) != identifier or hashlib.sha256(raw).hexdigest() != card["sha256"]:
        raise ValueError("Package integrity check failed")
    model = Booster(model_str=raw.decode())
    if (
        model.feature_name() != [m["name"] for m in card["contract"]["schema"]]
        or model.num_trees() != card["rounds"]
    ):
        raise ValueError("Feature signature or tree count changed")
    return card, model


def require_eligible(card: dict, expected: dict) -> None:
    if expected != card["contract"]:
        raise ValueError("Incompatible dataset, features, horizon or policy")
    result = card["validation"]
    checks = gates(result)
    widths = result["intervals"]["widths"]
    if result["checks"] != checks or not all(checks.values()):
        raise ValueError("Validation gates failed")
    if (
        result["intervals"]["level"] != 0.9
        or len(widths) != len(EDGES) + 1
        or min(widths) < 0
        or not np.isfinite(widths).all()
    ):
        raise ValueError("Invalid uncertainty intervals")


def verify(home: Path, identifier: str, f: Features, minutes: int, threads: int = 1) -> dict:
    """Re-evaluate both May stages from the immutable model before changing service."""
    card, model = load_package(home, identifier)
    require_eligible(card, contract(f, minutes))
    if validate(f, model, minutes, threads) != card["validation"]:
        raise ValueError("Validation results do not reproduce")
    return card


def train_candidate(home: Path, f: Features, minutes: int, rounds: int, threads: int = 2) -> dict:
    """Store a reproducible release separately from run-specific time and hardware."""
    if not 1 <= rounds <= 512 or not 1 <= threads <= 16:
        raise ValueError("Specify 1-512 rounds and 1-16 CPU workers")
    config = contract(f, minutes)
    study = f.panel.study
    started = time.perf_counter()
    with threadpool_limits(limits=threads):
        t, z = f.rows("train", minutes, study.max_train_rows)
        e = f.examples(t, z, minutes)
        if not len(e.y) or not np.isfinite(e.y).all() or not np.isfinite(e.x.to_numpy()).all():
            raise ValueError("Training data must be complete")
        before_fit = time.perf_counter()
        fit = fit_lightgbm(e.x, e.y, study.seed, threads, rounds)
        fit_seconds = time.perf_counter() - before_fit
        model = fit.booster_
        if model.num_trees() != rounds:
            raise ValueError("Training stopped before the requested round")
        raw = model.model_to_string().encode()
        gain = model.feature_importance(importance_type="gain")
        shares = dict(
            zip(model.feature_name(), (gain / max(float(gain.sum()), 1)).tolist(), strict=True)
        )
        rows = len(e.y)
        del e
        result = validate(f, model, minutes, threads)
    card = dict(
        contract=config,
        rounds=rounds,
        training_rows=rows,
        sha256=hashlib.sha256(raw).hexdigest(),
        parameters=fit.get_params(),
        gain=shares,
        validation=result,
        versions={
            name: version(name)
            for name in (
                "lightgbm",
                "numpy",
                "scipy",
                "scikit-learn",
                "pandas",
                "holidays",
                "geopandas",
                "shapely",
                "pyproj",
            )
        },
    )
    identifier = digest(card)
    folder = location(home, identifier)
    folder.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=folder.parent) as tmp:
        staged = Path(tmp) / identifier
        staged.mkdir()
        (staged / "model.txt").write_bytes(raw)
        write_json(staged / "card.json", card)
        try:
            staged.rename(folder)
        except OSError:
            if not folder.is_dir():
                raise
            # Identical concurrent writers can converge only on the same checked bytes.
            load_package(home, identifier)
    return dict(
        id=identifier,
        revision=revision(),
        completed_utc=datetime.now(UTC).isoformat(),
        fit_seconds=round(fit_seconds, 6),
        elapsed_seconds=round(time.perf_counter() - started, 6),
        hardware=dict(
            cpu=platform.processor() or platform.machine(),
            ram_bytes=psutil.virtual_memory().total,
            logical_cpus=psutil.cpu_count(),
            os=platform.system(),
            python=platform.python_version(),
        ),
    )
