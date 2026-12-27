"""Historical map layers with exact denominators, selection filters and provenance."""

from pathlib import Path
from threading import Lock
from typing import Annotated, Any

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


class PlaceFilter(Selection):
    category: str | None = Field(None, min_length=1, max_length=36)
    q: str | None = Field(None, min_length=1, max_length=80)


class HeatQuery(PlaceFilter):
    sigma_m: int = Field(500, description="Gaussian standard deviation in metres. 250, 500 or 1000")


class PlacesQuery(PlaceFilter):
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


class Stop(BaseModel):
    value: float
    color: str


class Intensity(BaseModel):
    dataset: str
    geography: str
    source: Source
    filters: HeatQuery
    matched: int
    unassigned: int
    bounds: tuple[float, float, float, float]
    metric_epsg: int
    display_epsg: int
    cell_m: int
    image_pixels: int
    peak_per_km2: float
    levels: list[Stop]
    volume: float
    png: str | None = Field(description="Base64 RGBA PNG. Null for an empty layer.")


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
    raster_lock = Lock()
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

    @api.get("/intensity")
    def intensity(
        filters: Annotated[HeatQuery, Query()], index: Annotated[Places, Depends(load)]
    ) -> Intensity:
        """Historical OSM element density. Gaussian kernel evaluated on a padded 100 m grid."""
        from geomind.geospatial.intensity import render

        data.keys(filters.ids)
        rows = index.rows(filters.ids, filters.category, filters.q)
        src: dict[str, Any] = index.source
        credit = " · ".join([src["attribution"], src["license"], src["as_of"]])
        with raster_lock:
            image = render(index.xy[rows], tuple(src["bounds"]), filters.sigma_m, credit)
        return Intensity.model_validate(
            {
                "dataset": data.meta["dataset"],
                "geography": "full" if data.precise else "display",
                "source": src,
                "filters": filters,
                "matched": len(rows),
                "unassigned": int(np.count_nonzero(index.zones[rows] == 0)),
                **image,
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
