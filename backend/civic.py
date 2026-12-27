"""Read-only NYC community context with explicit coverage and spatial support."""

from pathlib import Path
from threading import Lock
from typing import Annotated, Literal
from zipfile import BadZipFile

import numpy as np
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from backend.snapshot import Snapshot
from geomind.geospatial.civic import (
    AREA_LAYERS,
    BOROUGHS,
    DEFAULT,
    HISTORY,
    MEASURES,
    MONTHS,
    TITLES,
    Civic,
)
from geomind.research.location_evidence import Study, verified

LayerName = Literal["crashes", "permits", "meters", "facilities", "blockfaces"]


class Filters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    layer: LayerName = "crashes"
    month: str | None = Field(None, pattern=r"^[0-9]{4}-(0[1-9]|1[0-2])$")
    measure: str | None = Field(None, min_length=1, max_length=32)
    group: str = Field(DEFAULT, min_length=1, max_length=100)
    ids: list[int] | None = Field(None, min_length=1, max_length=263)


class Tally(BaseModel):
    reported: int
    unplaced: int
    mapped: int
    selected: int


class LocalValue(BaseModel):
    label: str
    value: int
    selected: bool
    zone_id: int | None = None


class Period(Tally):
    month: str


class Layer(BaseModel):
    dataset: str
    release: str
    label: str
    filters: Filters
    support: Literal["borough", "zone"]
    time_basis: Literal["crash_date", "permit_start", "inventory"]
    source: str
    updated: str
    credit: str
    measures: dict[str, str]
    groups: list[str]
    measure: str
    totals: Tally
    breakdown: dict[str, Tally]
    monthly: list[Period]
    values: list[LocalValue]
    unsupported: list[int]
    source_rows: int


def analyze(data: Snapshot, archive: Civic, spec: Filters) -> Layer:
    name = spec.layer
    measures = MEASURES[name]
    dimension = spec.measure or next(iter(measures))
    manifest = archive.manifest
    available = manifest["layers"][name]["groups"]
    if dimension not in measures or spec.group not in available:
        raise ValueError("This metric or group is unavailable for the selected layer")
    if spec.month and (name not in HISTORY or spec.month not in MONTHS):
        raise ValueError("Choose a study month only for a dated historical layer")
    m = MONTHS.index(spec.month) + 1 if spec.month else 0
    i = list(measures).index(dimension)
    matrix = archive.counts[name][:, available.index(spec.group)]
    indices = data.keys(spec.ids)
    areas = name in AREA_LAYERS
    unsupported = []
    if areas:
        scope = {data.zones[idx]["borough"] for idx in indices}
        labels = list(BOROUGHS)
        selected = np.array([b in scope for b in labels])
        if spec.ids:
            unsupported = [
                data.ids[idx] for idx in indices if data.zones[idx]["borough"] not in labels
            ]
    else:
        labels = [z["name"] for z in data.zones]
        selected = np.zeros(len(labels), dtype=bool)
        selected[indices] = True

    def total(month: int, col: int) -> Tally:
        values = matrix[month, col]
        return Tally(
            reported=int(values.sum()),
            unplaced=int(values[0]),
            mapped=int(values[1:].sum()),
            selected=int(values[1:][selected].sum()),
        )

    record = manifest["source_receipt"]["assets"][name]
    return Layer(
        dataset=data.meta["dataset"],
        release=manifest["release"],
        label=TITLES[name],
        filters=spec,
        support="borough" if areas else "zone",
        time_basis="crash_date"
        if name == "crashes"
        else "permit_start"
        if name == "permits"
        else "inventory",
        source="https://data.cityofnewyork.us/d/" + record["asset"],
        updated=record["source_update"],
        credit=record["catalog"]["provider"],
        source_rows=record["total"],
        measures=measures,
        groups=available,
        measure=dimension,
        totals=total(m, i),
        breakdown={k: total(m, j) for j, k in enumerate(measures)},
        monthly=[
            Period(month=month, **total(j, i).model_dump()) for j, month in enumerate(MONTHS, 1)
        ]
        if name in HISTORY
        else [],
        values=[
            LocalValue(
                label=label,
                zone_id=None if areas else data.ids[j],
                selected=bool(selected[j]),
                value=int(matrix[m, i, j + 1]),
            )
            for j, label in enumerate(labels)
        ],
        unsupported=unsupported,
    )


def routes(data: Snapshot, evidence: Path | None = None) -> APIRouter:
    api = APIRouter(tags=["City context"])
    lock = Lock()
    archive: Civic | None = None

    def source() -> Civic:
        nonlocal archive
        with lock:
            if archive is None:
                try:
                    archive = Civic(data.path / "civic", data.meta)
                except (
                    OSError,
                    ValueError,
                    TypeError,
                    KeyError,
                    IndexError,
                    BadZipFile,
                    EOFError,
                ) as exc:
                    raise HTTPException(
                        503, "Verified NYC civic data unavailable for this study"
                    ) from exc
            return archive

    @api.get("/map/civic")
    def layer(spec: Annotated[Filters, Query()], cube: Annotated[Civic, Depends(source)]) -> Layer:
        """Zone counts for geocoded city reports, meter records and facility records.

        Permits and block faces return whole boroughs. IDs select their containing boroughs,
        deduplicated. Rows outside the five boroughs are listed in unsupported. The reported total
        includes unplaced records. Monthly distinct permit IDs overlap across months.
        """
        return analyze(data, cube, spec)

    @api.get("/map/civic/manifest")
    def manifest(cube: Annotated[Civic, Depends(source)]) -> dict:
        """Return the spatial audit, source URLs, hashed projections and catalog metadata."""
        return cube.manifest

    @api.get("/map/civic/scale-study")
    def scales(cube: Annotated[Civic, Depends(source)]) -> Study:
        """Fixed historical location experiment. Only aggregate loss and coverage are published."""
        path = evidence or Path(__file__).resolve().parents[1] / "reports/location-scale.json"
        try:
            return verified(path, data.meta, cube)
        except (OSError, ValueError, TypeError, KeyError, IndexError) as exc:
            raise HTTPException(503, "Location study unavailable for this release") from exc

    return api
