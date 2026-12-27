"""Integrity and scope checks for the aggregate H3 comparison distributed with the app."""

from collections.abc import Mapping
from math import isclose, log
from pathlib import Path
from typing import Annotated, Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field

from geomind.geospatial.civic import MONTHS, Civic
from geomind.io import fingerprint, read_json
from geomind.research.locations import BLOCK, BOOTSTRAPS, MIX, SCALES, SEED, block_days

Hash = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class Delta(Contract):
    dates_higher: int
    dates_lower: int
    dates_tied: int
    delta_nats: float
    low: float
    high: float


class Fit(Contract):
    groups: int = Field(gt=0)
    training_reports: int = Field(gt=0)
    mean_nats: float = Field(ge=0)
    gain_over_uniform_nats: float
    top_decile_capture: float = Field(ge=0, le=1)
    zero_training_group_fraction: float = Field(ge=0, le=1)


class HeldOut(Fit):
    vs_7: Delta


class Trial(Contract):
    training_end_month: int
    mix: float
    june: dict[str, Fit]


class Day(Contract):
    day: int = Field(ge=1, le=30)
    events: int = Field(ge=0)
    sum_delta: float


class Sample(Contract):
    reported: int
    unplaced: int
    included: int


class Study(Contract):
    id: str
    dataset: str
    civic: str
    protocol_revision: str = Field(pattern=r"^[a-f0-9]{40}$")
    source_sha256: dict[str, Hash]
    code_sha256: dict[str, Hash]
    geography_sha256: Hash
    cells_sha256: Hash
    h3: dict[str, str]
    spatial_audit: dict
    target: str
    coverage: dict[str, Sample]
    calendar: dict[str, list[int]]
    support: int = Field(gt=0)
    choice: Literal[7, 8, 9, 10]
    smoothing: float
    uniform_nats: float
    may: dict[str, Fit]
    june: dict[str, HeldOut]
    primary: Delta
    primary_by_day: list[Day]
    resampling: dict
    sensitivity: list[Trial]


def check_days(study: Study) -> None:
    rows = study.primary_by_day
    loss = np.array([row.sum_delta for row in rows])
    counts = np.array([row.events for row in rows])
    if (
        [row.day for row in rows] != list(range(1, 31))
        or int(counts.sum()) != study.coverage[MONTHS[-1]].included
        or study.resampling.get("seed") != SEED
        or study.resampling.get("block_days") != BLOCK
        or study.resampling.get("samples") != BOOTSTRAPS
    ):
        raise ValueError("Calendar or resampling plan differs")
    # Check the released interval using only counts and daily contrast sums.
    draw = block_days(30)
    den = counts[draw].sum(axis=1)
    if (den <= 0).any():
        raise ValueError("Missing resampled events")
    low, high = np.quantile(loss[draw].sum(axis=1) / den, [0.025, 0.975])
    d = study.primary
    if (
        not np.allclose(
            [loss.sum() / counts.sum(), low, high],
            [d.delta_nats, d.low, d.high],
            atol=1e-11,
            rtol=0,
        )
        or d.dates_lower != (loss < 0).sum()
        or d.dates_higher != (loss > 0).sum()
        or d.dates_tied != ((loss == 0) & (counts > 0)).sum()
    ):
        raise ValueError("The primary interval is inconsistent with daily losses")


def check_scores(study: Study) -> None:
    keys = [str(k) for k in SCALES]
    if (
        study.calendar != {"train": [1, 2, 3], "excluded": [4], "select": [5], "test": [6]}
        or study.smoothing != MIX
        or set(study.may) != set(keys)
        or set(study.june) != set(keys)
        or study.june["10"].groups != study.support
        or not isclose(study.uniform_nats, log(study.support))
        or [(item.training_end_month, item.mix) for item in study.sensitivity]
        != [(1, MIX), (2, MIX), (3, 0.05), (3, 0.25)]
    ):
        raise ValueError("Unexpected comparison design")
    chosen = min(keys, key=lambda k: study.may[k].mean_nats)
    if str(study.choice) != chosen or study.primary != study.june[chosen].vs_7:
        raise ValueError("Scale choice differs from validation")
    variants: list[tuple[int, Mapping[str, Fit]]] = [
        (3, study.may),
        (3, study.june),
        *((row.training_end_month, row.june) for row in study.sensitivity),
    ]
    for end, values in variants:
        count = sum(study.coverage[k].included for k in MONTHS[:end])
        if set(values) != set(keys) or any(
            f.training_reports != count
            or f.groups != study.june[k].groups
            or not isclose(
                f.mean_nats + f.gain_over_uniform_nats, study.uniform_nats, abs_tol=1e-11, rel_tol=0
            )
            for k, f in values.items()
        ):
            raise ValueError("Incorrect training count or score")
    base = study.june["7"].mean_nats
    for fit in study.june.values():
        if (
            not isclose(fit.mean_nats - base, fit.vs_7.delta_nats, rel_tol=0, abs_tol=1e-11)
            or fit.vs_7.low > fit.vs_7.high
        ):
            raise ValueError("Invalid paired score")


def verified(path: Path, meta: dict, city: Civic) -> Study:
    raw = read_json(path)
    if raw["id"] != fingerprint({k: v for k, v in raw.items() if k != "id"}):
        raise ValueError("Location report digest mismatch")
    study = Study.model_validate(raw)
    parts = city.manifest["source_receipt"]["assets"]["crashes"]["parts"]
    if (
        study.dataset != meta["dataset"]
        or study.civic != city.manifest["release"]
        or study.geography_sha256 != meta["files"]["analysis.parquet"]
        or study.source_sha256 != {k: v["sha256"] for k, v in parts.items()}
        or set(study.coverage) != set(MONTHS)
    ):
        raise ValueError("Incompatible geographic study")
    for i, month in enumerate(MONTHS, 1):
        row = city.counts["crashes"][i, 0, 0]
        expected = Sample(
            reported=int(row.sum()), unplaced=int(row[0]), included=int(row[1:].sum())
        )
        if study.coverage[month] != expected:
            raise ValueError("Reports do not reconcile to the civic layer")
    check_scores(study)
    check_days(study)
    return study
