"""Historical mobility by local pickup period. No forecasts consume this sidecar."""

import csv
import io
import threading
from collections.abc import Iterator
from typing import Annotated, Literal

import numpy as np
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend.snapshot import Snapshot
from geomind.lake.patterns import BANDS, PERIODS, UNRESOLVED, Calendar, Patterns

Days = Literal["all", "weekday", "weekend"]
Daypart = Literal["all", "overnight", "morning", "afternoon", "evening"]
WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    month: str | None = Field(None, pattern=r"^[0-9]{4}-(0[1-9]|1[0-2])$")
    days: Days = "all"
    period: Daypart = "all"
    ids: list[int] | None = Field(None, min_length=1, max_length=263)
    origin_area: str | None = Field(None, min_length=1, max_length=32)
    destination_area: str | None = Field(None, min_length=1, max_length=32)
    limit: int = Field(24, ge=1, le=120)

    @model_validator(mode="after")
    def paired_areas(self) -> "Selection":
        if (self.origin_area is None) != (self.destination_area is None):
            raise ValueError("A corridor requires both areas")
        return self


class Summary(BaseModel):
    label: str
    intervals: int
    dates: int
    total: int
    mean: float | None


class ZoneTotals(BaseModel):
    zone_id: int
    origin: bool
    pickups: int | None
    paired: int | None
    to_zone: int
    same: int | None


class Flow(BaseModel):
    origin: int
    destination: int
    trips: int


class Corridor(BaseModel):
    paired: int
    same_zone: int
    shown: int
    links: list[Flow]


class Distribution(BaseModel):
    dataset: str
    archive: str
    filters: Selection
    intervals: int
    dates: int
    pickups: int
    paired: int
    unresolved: dict[str, int]
    same_zone: int
    areas: list[str]
    matrix: list[list[int]]
    distances: dict[str, int]
    hours: list[Summary]
    weekdays: list[Summary]
    months: list[Summary]
    zones: list[ZoneTotals]
    corridor: Corridor
    airports: list[int]
    historical: Literal[True] = True


class Mobility:
    def __init__(self, data: Snapshot, counts: Patterns):
        self.data = data
        self.counts = counts
        self.city = counts.calendar
        self.areas = sorted({z["borough"] for z in data.zones})
        self.region = np.array([self.areas.index(z["borough"]) for z in data.zones])
        self.airports = [z["zone_id"] for z in data.zones if z["airport"]]
        self.total = data.pickups.sum(axis=1, dtype=np.int64)

    def selected(self, spec: Selection) -> tuple[np.ndarray, np.ndarray]:
        """Return the block mask for the full calendar and for the requested month."""
        slots = np.arange(self.city.blocks)
        mask = np.ones(len(slots), dtype=bool)
        if spec.days != "all":
            mask &= (slots % 8 >= 4) == (spec.days == "weekend")
        if spec.period != "all":
            mask &= (slots % 4) == PERIODS.index(spec.period)
        if spec.month is None:
            return mask, mask
        if spec.month not in self.city.months:
            raise ValueError("Month outside the study")
        return mask, mask & (slots // 8 == self.city.months.index(spec.month))

    def matrix(self, spec: Selection) -> tuple[np.ndarray, np.ndarray]:
        _, blocks = self.selected(spec)
        origin = np.zeros(len(self.data.ids), dtype=bool)
        origin[self.data.keys(spec.ids)] = True
        table = self.counts.flows[blocks].sum(axis=0, dtype=np.int64)
        table[~origin] = 0
        return table, origin

    def corridor(self, flows: np.ndarray, spec: Selection) -> np.ndarray:
        """An area pair narrows links only. Context totals keep the selected origins."""
        if spec.origin_area is None:
            return flows
        if spec.origin_area not in self.areas or spec.destination_area not in self.areas:
            raise ValueError("Unrecognized corridor")
        a = self.region == self.areas.index(spec.origin_area)
        b = self.region == self.areas.index(spec.destination_area)
        return np.where(a[:, None] & b[None, :], flows, 0)

    def analyze(self, spec: Selection) -> Distribution:
        counts, origin = self.matrix(spec)
        n = len(origin)
        flows = counts[:, :n]
        matched = self.corridor(flows, spec)
        pairs = int(matched.sum())
        within = int(np.trace(matched))
        # Select distinct-zone links. Use row-major order to break ties by location ID.
        if matched is flows:
            matched = matched.copy()
        np.fill_diagonal(matched, 0)
        positions = np.flatnonzero(matched)
        positions = positions[np.argsort(-matched.ravel()[positions], kind="stable")[: spec.limit]]
        links = [
            Flow(origin=self.data.ids[a], destination=self.data.ids[b], trips=int(matched[a, b]))
            for a, b in zip(*np.unravel_index(positions, matched.shape), strict=True)
        ]
        available, narrowed = self.selected(spec)
        current = narrowed[self.city.slot]
        calendar = available[self.city.slot]
        selected = (
            self.total if origin.all() else self.data.pickups[:, origin].sum(axis=1, dtype=np.int64)
        )
        distances = self.counts.distances[narrowed][:, origin, :].sum(axis=(0, 1), dtype=np.int64)
        origin_totals = counts.sum(axis=1)
        arrivals = flows.sum(axis=0)
        paired = flows.sum(axis=1)
        total = int(origin_totals.sum())
        if int(selected[current].sum()) != total or int(distances.sum()) != total:
            raise ValueError("Selected counts do not reconcile")
        grid = np.zeros((len(self.areas), len(self.areas)), dtype=np.int64)
        np.add.at(grid, (self.region[:, None], self.region[None, :]), flows)
        return Distribution(
            dataset=self.data.meta["dataset"],
            archive=self.counts.id,
            filters=spec,
            pickups=total,
            intervals=int(current.sum()),
            dates=int(np.unique(self.city.date[current]).size),
            paired=int(flows.sum()),
            same_zone=int(np.trace(flows)),
            areas=self.areas,
            matrix=grid.tolist(),
            distances=dict(zip(BANDS, distances.tolist(), strict=True)),
            unresolved=dict(zip(UNRESOLVED, counts[:, n:].sum(axis=0).tolist(), strict=True)),
            hours=profile(
                self.city,
                selected,
                current,
                self.city.hour,
                tuple(f"{h:02}:00" for h in range(24)),
                hourly=True,
            ),
            weekdays=profile(self.city, selected, current, self.city.weekday, WEEKDAYS),
            months=profile(self.city, selected, calendar, self.city.month, tuple(self.city.months)),
            zones=[
                ZoneTotals(
                    zone_id=z,
                    origin=bool(origin[i]),
                    pickups=int(origin_totals[i]) if origin[i] else None,
                    paired=int(paired[i]) if origin[i] else None,
                    to_zone=int(arrivals[i]),
                    same=int(flows[i, i]) if origin[i] else None,
                )
                for i, z in enumerate(self.data.ids)
            ],
            corridor=Corridor(
                paired=pairs, same_zone=within, shown=sum(x.trips for x in links), links=links
            ),
            airports=self.airports,
        )

    def csv(self, spec: Selection) -> Iterator[str]:
        counts, selected = self.matrix(spec)
        matrix = self.corridor(counts[:, : len(selected)], spec)
        return write_matrix(
            self.data.ids, spec, self.counts.id, matrix, selected, self.region, self.areas
        )


def profile(
    city: Calendar,
    values: np.ndarray,
    valid: np.ndarray,
    axis: np.ndarray,
    labels: tuple[str, ...],
    *,
    hourly: bool = False,
) -> list[Summary]:
    """Means use actual observed hours or distinct service dates, including zero-pickup days."""
    group = axis[valid]
    sums = np.bincount(group, weights=values[valid], minlength=len(labels))
    bins = np.bincount(group, minlength=len(labels))
    date_and_group = np.unique(city.date[valid] * len(labels) + group)
    dates = np.bincount(date_and_group % len(labels), minlength=len(labels))
    result = []
    for i, label in enumerate(labels):
        support = bins[i] / 4 if hourly else dates[i]
        result.append(
            Summary(
                label=label,
                intervals=int(bins[i]),
                dates=int(dates[i]),
                total=int(sums[i]),
                mean=round(float(sums[i] / support), 3) if support else None,
            )
        )
    return result


def write_matrix(
    ids: list[int],
    spec: Selection,
    archive: str,
    flows: np.ndarray,
    selected: np.ndarray,
    region: np.ndarray,
    areas: list[str],
) -> Iterator[str]:
    """Stream one origin at a time. Only counts and trusted identifiers enter the CSV."""
    stream = io.StringIO(newline="")
    out = csv.writer(stream)
    out.writerow(["archive", "pickup_month", "days", "period", "origin", "destination", "trips"])
    prefix = (archive, spec.month or "all", spec.days, spec.period)
    for a, zone in enumerate(ids):
        if not selected[a] or (spec.origin_area and areas[region[a]] != spec.origin_area):
            continue
        out.writerows(
            (*prefix, zone, target, int(flows[a, b]))
            for b, target in enumerate(ids)
            if not spec.destination_area or areas[region[b]] == spec.destination_area
        )
        yield stream.getvalue()
        stream.seek(0)
        stream.truncate()
    if stream.tell():
        yield stream.getvalue()


def routes(data: Snapshot) -> APIRouter:
    api = APIRouter(tags=["Mobility"])
    lock = threading.Lock()
    loaded: Mobility | None = None

    def source() -> Mobility:
        nonlocal loaded
        with lock:
            if loaded is None:
                try:
                    loaded = Mobility(
                        data, Patterns(data.path / "patterns", data.meta, data.pickups)
                    )
                except (OSError, KeyError, TypeError, ValueError, IndexError) as exc:
                    raise HTTPException(
                        503, "Verified origin-destination data unavailable for this release"
                    ) from exc
        return loaded

    @api.get("/mobility/patterns")
    def patterns(
        spec: Annotated[Selection, Query()], archive: Annotated[Mobility, Depends(source)]
    ) -> Distribution:
        """Pickup-time profiles, complete borough matrix and strongest cross-zone links.

        The month selector leaves the monthly comparison visible. Area filters apply to the
        corridor and the matrix download. Zone IDs always refer to origins.
        """
        return archive.analyze(spec)

    @api.get(
        "/mobility/od.csv",
        response_class=StreamingResponse,
        responses={200: {"content": {"text/csv": {}}}},
    )
    def matrix_csv(
        spec: Annotated[Selection, Query()], archive: Annotated[Mobility, Depends(source)]
    ) -> StreamingResponse:
        """All valid destination counts, including zeros and same-zone trips, ignoring display limit."""
        return StreamingResponse(
            archive.csv(spec),
            media_type="text/csv",
            headers={
                "Content-Disposition": 'attachment; filename="geomind-od.csv"',
                "Cache-Control": "private, no-cache",
            },
        )

    return api
