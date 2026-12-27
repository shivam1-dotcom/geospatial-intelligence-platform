"""Historical map layers with exact denominators, selection filters and provenance."""

from pathlib import Path
from threading import Lock
from typing import Annotated

import numpy as np
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from backend.snapshot import Snapshot
from geomind.geospatial.places import MAX_RESOLUTION, MIN_RESOLUTION, Places


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ids: list[int] | None = Field(None, min_length=1, max_length=263)


class Window(Selection):
    start: int = Field(ge=0, description="First 15-minute interval included")
    end: int = Field(ge=1, description="Exclusive stop index, up to and including bins")


class ZoneTotals(BaseModel):
    zone_id: int
    pickups: int | None
    arrivals: int | None
    missing_pickup_bins: int
    missing_arrival_bins: int


class Totals(BaseModel):
    dataset: str
    start: str
    end: str
    filters: Window
    intervals: int
    pickups: int | None
    arrivals: int | None
    zones: list[ZoneTotals]


def summarize(data: Snapshot, filters: Window) -> Totals:
    """A count across any unobserved bin is unknown. Preserve a genuine observed zero."""
    if not filters.start < filters.end <= len(data.pickups):
        raise ValueError("End must be after start and within the historical window")
    keys = data.keys(filters.ids)
    span = slice(filters.start, filters.end)

    def add(values: np.ndarray) -> tuple[list[int | None], list[int], int | None]:
        summed = values[span].sum(axis=0, dtype=np.float64)[keys]
        counts = [int(v) if np.isfinite(v) else None for v in summed]
        missing = np.sum(~np.isfinite(values[span]), axis=0)[keys].tolist()
        return counts, missing, int(summed.sum()) if np.isfinite(summed).all() else None

    pickups, absent_pickups, total = add(data.pickups)
    arrivals, absent_arrivals, inbound = add(data.arrivals)
    return Totals(
        dataset=data.meta["dataset"],
        start=data.stamp(filters.start),
        end=data.stamp(filters.end),
        filters=filters,
        intervals=filters.end - filters.start,
        pickups=total,
        arrivals=inbound,
        zones=[
            ZoneTotals(
                zone_id=data.ids[k],
                pickups=pickups[i],
                arrivals=arrivals[i],
                missing_pickup_bins=absent_pickups[i],
                missing_arrival_bins=absent_arrivals[i],
            )
            for i, k in enumerate(keys)
        ],
    )


class PlacesQuery(Selection):
    category: str | None = Field(None, min_length=1, max_length=36)
    q: str | None = Field(None, min_length=1, max_length=80)
    resolution: int = Field(8, ge=MIN_RESOLUTION, le=MAX_RESOLUTION)


class DetailQuery(PlacesQuery):
    offset: int = Field(0, ge=0)
    limit: int = Field(20, ge=1, le=100)


class Source(BaseModel):
    version: str
    as_of: str
    sha256: str
    bounds: tuple[float, float, float, float]
    categories: dict[str, int]
    unassigned: int
    multiple_zones: int
    attribution: str
    license: str


class Cell(BaseModel):
    cell: str
    count: int
    point: tuple[float, float]
    ring: list[tuple[float, float]]


class Grid(BaseModel):
    dataset: str
    geography: str
    source: Source
    filters: PlacesQuery
    matched: int
    unassigned: int
    cells: list[Cell]


class Element(BaseModel):
    ref: str
    name: str | None
    category: str
    point: tuple[float, float]
    zone_id: int | None


class Details(BaseModel):
    dataset: str
    version: str
    cell: str
    filters: DetailQuery
    total: int
    places: list[Element]


def routes(data: Snapshot, root: Path) -> APIRouter:
    api = APIRouter(tags=["Geography"], prefix="/map")
    lock = Lock()
    layer: Places | None = None

    def load() -> Places:
        nonlocal layer
        with lock:
            if layer is None:
                try:
                    layer = Places(root, data.ids, data.geometries)
                except (OSError, ValueError, KeyError, TypeError, EOFError) as exc:
                    raise HTTPException(503, "Verified place layer unavailable") from exc
        return layer

    @api.get("/window")
    def window(filters: Annotated[Window, Query()]) -> Totals:
        """Pickups by start time and arrivals by end time in the same half-open time range."""
        return summarize(data, filters)

    @api.get("/places")
    def grid(
        filters: Annotated[PlacesQuery, Query()], index: Annotated[Places, Depends(load)]
    ) -> Grid:
        """Occupied H3 cells and cluster means. With no zone filter, include the whole extract."""
        data.keys(filters.ids)
        rows = index.rows(filters.ids, filters.category, filters.q)
        return Grid.model_validate(
            {
                "dataset": data.meta["dataset"],
                "geography": "full" if data.precise else "display",
                "source": index.source,
                "filters": filters,
                "matched": len(rows),
                "unassigned": int(np.count_nonzero(index.zones[rows] == 0)),
                "cells": index.grid(filters.resolution, rows),
            }
        )

    @api.get("/places/{cell}")
    def members(
        cell: str, filters: Annotated[DetailQuery, Query()], index: Annotated[Places, Depends(load)]
    ) -> Details:
        """Original OSM element IDs and mapped coordinates in archive order, 100 per page at most."""
        if len(cell) != 15 or any(c not in "0123456789abcdef" for c in cell):
            raise ValueError("Expected a canonical lowercase H3 cell ID")
        data.keys(filters.ids)
        count, places = index.members(
            filters.resolution,
            index.rows(filters.ids, filters.category, filters.q),
            cell,
            filters.offset,
            filters.limit,
        )
        return Details.model_validate(
            {
                "dataset": data.meta["dataset"],
                "version": index.source["version"],
                "cell": cell,
                "filters": filters,
                "total": count,
                "places": places,
            }
        )

    return api
