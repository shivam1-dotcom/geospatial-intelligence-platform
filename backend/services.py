"""Compare recorded TLC pickup streams. Unit of observation is a trip record."""

import csv
import io
import threading
from datetime import timedelta
from typing import Annotated, Literal
from zipfile import BadZipFile

import numpy as np
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field

from backend.patterns import Daypart, Days
from backend.snapshot import Snapshot
from geomind.config import NY
from geomind.lake.patterns import PERIODS
from geomind.lake.services import Services


class Filters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    month: str | None = Field(None, pattern=r"^[0-9]{4}-(0[1-9]|1[0-2])$")
    days: Days = "all"
    period: Daypart = "all"
    ids: list[int] | None = Field(None, min_length=1, max_length=263)


class Counts(BaseModel):
    yellow: int
    green: int
    fhvhv: int
    total: int


class Period(Counts):
    label: str
    hours: int
    dates: int


class Area(Counts):
    label: str
    origins: int


class Origin(Counts):
    zone_id: int
    selected: bool


class Comparison(BaseModel):
    dataset: str
    release: str
    historical: Literal[True] = True
    filters: Filters
    totals: Period
    zones: list[Origin]
    areas: list[Area]
    airports: list[int]
    local_hours: list[Period]
    months: list[Period]
    dates: list[Period]


def values(row: np.ndarray) -> dict[str, int]:
    yellow, green, fhvhv = map(int, row)
    return dict(yellow=yellow, green=green, fhvhv=fhvhv, total=yellow + green + fhvhv)


class ComparisonStudy:
    def __init__(self, data: Snapshot, panel: Services):
        self.data = data
        self.panel = panel
        self.hours = panel.city.hour[::4]
        self.dates = panel.city.date[::4]
        self.months = panel.city.month[::4]
        self.weekend = panel.city.weekday[::4] >= 5
        self.first = panel.city.first.astimezone(NY).date()
        self.areas = sorted({z["borough"] for z in data.zones})
        self.regions = np.array([z["borough"] for z in data.zones])
        self.airports = [z["zone_id"] for z in data.zones if z["airport"]]
        self.citywide = self.panel.counts.sum(axis=2, dtype=np.int64)

    def mask(self, spec: Filters) -> tuple[np.ndarray, np.ndarray]:
        base = np.ones(len(self.hours), dtype=bool)
        if spec.days != "all":
            base &= self.weekend == (spec.days == "weekend")
        if spec.period != "all":
            base &= self.hours // 6 == PERIODS.index(spec.period)
        if spec.month is None:
            return base, base
        months = self.panel.city.months
        if spec.month not in months:
            raise ValueError("Month outside the service study")
        return base, base & (self.months == months.index(spec.month))

    def analyze(self, spec: Filters) -> Comparison:
        origin = np.zeros(len(self.data.ids), dtype=bool)
        origin[self.data.keys(spec.ids)] = True
        base, mask = self.mask(spec)
        # Keep the city context on the map even for a single selected origin.
        cube = self.panel.counts
        by_zone = cube.sum(axis=1, dtype=np.int64, where=mask[None, :, None])
        if origin.all():
            series = self.citywide
        elif origin.sum() < 16:
            series = cube[:, :, origin].sum(axis=2, dtype=np.int64)
        else:
            series = cube.sum(axis=2, dtype=np.int64, where=origin[None, None, :])

        def period(label: str, selected: np.ndarray) -> Period:
            return Period(
                label=label,
                hours=int(selected.sum()),
                dates=len(np.unique(self.dates[selected])),
                **values(series[:, selected].sum(axis=1, dtype=np.int64)),
            )

        areas = []
        for name in self.areas:
            zones = origin & (self.regions == name)
            if zones.any():
                areas.append(
                    Area(
                        label=name,
                        origins=int(zones.sum()),
                        **values(by_zone[:, zones].sum(axis=1, dtype=np.int64)),
                    )
                )
        return Comparison(
            dataset=self.data.meta["dataset"],
            release=self.panel.release,
            filters=spec,
            totals=period("Selected origins", mask),
            zones=[
                Origin(zone_id=key, selected=bool(origin[i]), **values(by_zone[:, i]))
                for i, key in enumerate(self.data.ids)
            ],
            areas=areas,
            airports=self.airports,
            local_hours=[
                period(f"{hour:02}:00", mask & (self.hours == hour))
                for hour in np.unique(self.hours[mask])
            ],
            dates=[
                period((self.first + timedelta(days=int(i))).isoformat(), mask & (self.dates == i))
                for i in np.unique(self.dates[mask])
            ],
            months=[
                period(m, base & (self.months == i)) for i, m in enumerate(self.panel.city.months)
            ],
        )


def routes(data: Snapshot) -> APIRouter:
    api = APIRouter(tags=["Mobility"])
    lock = threading.Lock()
    cached: ComparisonStudy | None = None

    def source() -> ComparisonStudy:
        nonlocal cached
        with lock:
            if cached is None:
                try:
                    cached = ComparisonStudy(
                        data, Services(data.path / "services", data.meta, data.pickups)
                    )
                except (
                    OSError,
                    KeyError,
                    TypeError,
                    ValueError,
                    IndexError,
                    EOFError,
                    BadZipFile,
                ) as exc:
                    raise HTTPException(
                        503, "Verified service counts unavailable for this release"
                    ) from exc
        return cached

    @api.get("/mobility/services")
    def compare(
        spec: Annotated[Filters, Query()], archive: Annotated[ComparisonStudy, Depends(source)]
    ) -> Comparison:
        """Historical pickup records for three services on a shared local clock.

        Zone rows cover the study for geographic context. Totals and all charts use the selected
        origins. The month comparison keeps the other months and applies the same day and hour filters.
        A zero total has no defined service share.
        """
        return archive.analyze(spec)

    @api.get("/mobility/services/manifest")
    def manifest(archive: Annotated[ComparisonStudy, Depends(source)]) -> dict:
        """Provenance, raw and excluded rows, schemas and input digests for all three services."""
        return archive.panel.manifest

    @api.get(
        "/mobility/services.csv",
        response_class=Response,
        responses={200: {"content": {"text/csv": {}}}},
    )
    def by_origin(
        spec: Annotated[Filters, Query()], archive: Annotated[ComparisonStudy, Depends(source)]
    ) -> Response:
        """Complete selected pickup-zone counts under the current calendar filters."""
        result = archive.analyze(spec)
        buffer = io.StringIO()
        out = csv.writer(buffer)
        out.writerow(
            (
                "release",
                "month",
                "days",
                "period",
                "hours",
                "dates",
                "zone_id",
                "yellow",
                "green",
                "fhvhv",
                "total",
            )
        )
        for z in result.zones:
            if z.selected:
                out.writerow(
                    (
                        result.release,
                        spec.month or "all",
                        spec.days,
                        spec.period,
                        result.totals.hours,
                        result.totals.dates,
                        z.zone_id,
                        z.yellow,
                        z.green,
                        z.fhvhv,
                        z.total,
                    )
                )
        return Response(
            buffer.getvalue(),
            media_type="text/csv",
            headers={
                "Content-Disposition": 'attachment; filename="geomind-services.csv"',
                "Cache-Control": "private, no-cache",
            },
        )

    return api
