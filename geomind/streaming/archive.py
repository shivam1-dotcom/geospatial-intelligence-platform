"""Issue-time releases from historical archives. This module never calls the hindsight frame API."""

from collections.abc import Iterator
from datetime import UTC, date, datetime, time, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Literal

import numpy as np
from pydantic import AwareDatetime

from backend.snapshot import Snapshot
from geomind.config import NY
from geomind.environment.release import FILES
from geomind.io import verify_bundle
from geomind.streaming.events import (
    WINDOW,
    Data,
    Event,
    Position,
    Prediction,
    Record,
    Review,
    Traffic,
    Warning,
    Weather,
    ZoneCount,
)
from geomind.streaming.shuttle import Shuttle, loop
from geomind.traffic.replay import Replay
from geomind.transport.service import Streets

Horizon = Literal[15, 30, 60]
QUARTER = timedelta(seconds=WINDOW)
SPEEDS = (1, 10, 60, 360)


class Released(Record):
    start: AwareDatetime
    end: AwareDatetime
    pickups: list[int | None]
    arrivals: list[int | None]
    review_available: bool
    reviews: list[Review]


class Issued(Record):
    horizon: Horizon
    model: str
    run: str
    observed_through: AwareDatetime
    expected: list[float]
    lower: list[float]
    upper: list[float]


class Frame(Record):
    historical: Literal[True] = True
    dataset: str
    index: int
    issue: AwareDatetime
    zone_ids: list[int]
    released: Released | None
    forecast: Issued | None
    traffic_start: AwareDatetime | None
    traffic: list[Traffic]
    weather: list[Weather]
    warnings: list[Warning]
    vehicle: Position | None


class Archive:
    """A single source of truth for bounded exports and interactive transport."""

    def __init__(
        self,
        data: Snapshot,
        *,
        traffic: Path | None = None,
        environment: Path | None = None,
        anomalies: Path | None = None,
        streets: Streets | None = None,
    ):
        self.data = data
        root = data.path.parent
        traffic = traffic or root / "traffic"
        environment = environment or root / "environment"
        demand = (anomalies or root / "anomalies") / "demand"
        streets = streets or Streets(root / "osm-nyc")
        self.sources = {"mobility": data.meta["dataset"]}
        if data.meta["minutes"] != 15 or (
            data.forecasts.info and data.forecasts.info["available_after_bins"] != 1
        ):
            raise ValueError("This replay requires 15-minute bins and a one-bin mobility embargo")
        self.models = (
            list(data.forecasts.info["horizons"]["15"]["test"]) if data.forecasts.info else []
        )
        self.roads: Replay | None = None
        if (traffic / "manifest.json").is_file():
            self.roads = Replay(traffic)
            self.sources["traffic"] = self.roads.meta["id"]
            self.first_link = datetime.fromisoformat(self.roads.meta["start"]).astimezone(UTC)
        self.rain: np.ndarray | None = None
        self.stations: list[dict] = []
        if (environment / "manifest.json").is_file():
            env = verify_bundle(environment, FILES)
            self.sources["weather"] = env["id"]
            self.stations = env["daily"]["stations"]["precip_mm"]
            self.first_day = date.fromisoformat(env["first"])
            with np.load(environment / "daily.npz", allow_pickle=False) as z:
                self.rain = z["precip_mm_observed"]
            if self.rain.shape != (
                (date.fromisoformat(env["last"]) - self.first_day).days + 1,
                len(self.stations),
            ):
                raise ValueError("Incompatible gauge observations")
        self.flags: np.ndarray | None = None
        if (demand / "manifest.json").is_file():
            meta = verify_bundle(demand, ("signals.npz", "ranks.npz"))
            if meta["source"]["dataset"] == data.meta["dataset"]:
                self.first_review = meta["first"]
                self.sources["review"] = meta["id"]
                with np.load(demand / "signals.npz", allow_pickle=False) as z:
                    self.flags = z["direction"]
                if (
                    self.flags.shape != (meta["stop"] - self.first_review, len(data.ids))
                    or meta["source"]["zone_ids"] != data.ids
                    or data.stamp(self.first_review) != meta["start"]
                    or not np.isin(self.flags, [-1, 0, 1]).all()
                ):
                    raise ValueError("Incompatible review decisions")
        self.shuttle: Shuttle | None = None
        if (streets.path / "network.json").is_file() and {132, 230}.issubset(data.ids):
            self.shuttle = loop(
                streets.net,
                (230, 132),
                tuple(data.anchors[data.lookup[230]]),
                tuple(data.anchors[data.lookup[132]]),
            )
            self.sources["vehicle"] = self.shuttle.id
        self.frame = lru_cache(maxsize=32)(self._frame)

    def context(self) -> dict:
        return dict(
            historical=True,
            versions=self.sources,
            first=self.data.stamp(0),
            last=self.data.stamp(len(self.data.pickups) - 1),
            bins=len(self.data.pickups),
            forecast_start=self.data.meta["test_start"],
            default_index=self.data.meta["default_index"],
            models=self.models,
            speeds=SPEEDS,
            interval_seconds=WINDOW,
            timezone="America/New_York",
            links=self.roads.links if self.roads else [],
            gauges=self.stations,
            traffic_first=self.first_link.isoformat() if self.roads else None,
            shuttle=self.shuttle.schedule() if self.shuttle else None,
        )

    def index(self, stamp: datetime) -> int:
        if stamp.tzinfo is None:
            raise ValueError("Supply an explicit UTC offset for the issue time")
        i, fraction = divmod(stamp.astimezone(UTC) - self.data.first, QUARTER)
        if fraction or i < 0 or i >= len(self.data.pickups):
            raise ValueError("Choose a quarter-hour within the historical study")
        return i

    def _released(self, index: int, warnings: list[Warning]) -> Released | None:
        i = index - 2
        if i < 0:
            return None
        values, arrivals = self.data.pickups[i], self.data.arrivals[i]
        counts: list[int | None] = [int(x) if np.isfinite(x) else None for x in values]
        incoming = [int(x) if np.isfinite(x) else None for x in arrivals]
        reviews = []
        for z, c in zip(self.data.ids, counts, strict=True):
            if c is None:
                warnings.append(Warning(code="missing-pickups", entity=str(z)))
        evaluated = False
        if self.flags is not None and 0 <= (row := i - self.first_review) < len(self.flags):
            evaluated = True
            for j in np.flatnonzero(self.flags[row]):
                count = counts[j]
                if count is not None:
                    reviews.append(
                        Review(
                            zone=self.data.ids[j],
                            method="ensemble",
                            observed=count,
                            direction="higher" if self.flags[row, j] > 0 else "lower",
                        )
                    )
        return Released(
            start=datetime.fromisoformat(self.data.stamp(i)),
            end=datetime.fromisoformat(self.data.stamp(i + 1)),
            pickups=counts,
            arrivals=incoming,
            review_available=evaluated,
            reviews=reviews,
        )

    def _issued(
        self, index: int, horizon: Horizon, model: str | None, cutoff: datetime
    ) -> Issued | None:
        forecasts = self.data.forecasts
        name = forecasts.resolve(index, horizon, model)
        if name is None:
            return None
        point, lo, hi = forecasts.at(index, horizon, name)
        if (
            not np.isfinite(point + lo + hi).all()
            or (lo < 0).any()
            or (point < lo).any()
            or (point > hi).any()
        ):
            raise ValueError("Unusable archived prediction")
        return Issued(
            horizon=horizon,
            model=name,
            run=forecasts.run(name)["id"],
            observed_through=cutoff,
            expected=point.tolist(),
            lower=lo.tolist(),
            upper=hi.tolist(),
        )

    def _traffic(
        self, start: datetime, warnings: list[Warning]
    ) -> tuple[datetime | None, list[Traffic]]:
        road = self.roads
        readings = []
        if (
            road is None
            or not 0 <= (row := (start - self.first_link) // QUARTER) < road.meta["steps"]
        ):
            return None, []
        a = road.arrays
        for j, link in enumerate(road.links):
            name = str(link["id"])
            seconds, speed, n = a["seconds"][row, j], a["speed"][row, j], int(a["samples"][row, j])
            if not n or not np.isfinite(seconds + speed):
                warnings.append(Warning(code="missing-link", entity=name))
            else:
                readings.append(
                    Traffic(link=name, seconds=float(seconds), speed_mph=float(speed), samples=n)
                )
        return start.astimezone(NY), readings

    def _weather(self, day: date, warnings: list[Warning]) -> list[Weather]:
        """Leave one full civil day between the daily observation and its release."""
        weather = []
        if self.rain is not None and 0 <= (row := (day - self.first_day).days) < len(self.rain):
            for gauge, value in zip(self.stations, self.rain[row], strict=True):
                if np.isfinite(value):
                    weather.append(
                        Weather(day=day, gauge=gauge["id"], precipitation_mm=float(value))
                    )
                else:
                    warnings.append(Warning(code="missing-gauge", entity=gauge["id"]))
        return weather

    def _frame(self, index: int, horizon: Horizon = 15, model: str | None = None) -> Frame:
        self.data.check(index, 15)
        if horizon not in (15, 30, 60) or (model is not None and model not in self.models):
            raise ValueError("Unsupported forecast selection")
        issue = self.data.first + QUARTER * index
        local = issue.astimezone(NY)
        warnings: list[Warning] = []
        released = self._released(index, warnings)
        cutoff = issue - QUARTER
        forecast = self._issued(index, horizon, model, cutoff)
        ts, traffic = self._traffic(cutoff, warnings)
        weather = self._weather(local.date() - timedelta(days=2), warnings)
        vehicle = self.shuttle.position(index * WINDOW) if self.shuttle else None
        return Frame(
            dataset=self.sources["mobility"],
            index=index,
            issue=local,
            zone_ids=self.data.ids,
            released=released,
            forecast=forecast,
            traffic_start=ts,
            traffic=traffic,
            weather=weather,
            vehicle=vehicle,
            warnings=warnings,
        )

    def events(
        self, index: int, horizon: Horizon = 15, model: str | None = None
    ) -> Iterator[Event]:
        """Emit only new records released this quarter. IDs are stable across seeks and retries."""
        f = self.frame(index, horizon, model)
        issue = f.issue.astimezone(UTC)

        def event(source: str, when: datetime, key: str, value: Data) -> Event:
            return Event(
                study=f.dataset,
                source=source,
                key=f"{index}:{key}",
                occurred_at=when,
                available_at=issue,
                data=value,
            )

        if f.released:
            r = f.released
            for z, y, incoming in zip(f.zone_ids, r.pickups, r.arrivals, strict=True):
                if y is not None:
                    yield event(
                        "nyc-tlc-yellow",
                        r.start,
                        str(z),
                        ZoneCount(zone=z, pickups=y, arrivals=incoming),
                    )
            for review in r.reviews:
                yield event("reviews-" + self.sources["review"], r.start, str(review.zone), review)
        if f.forecast:
            p = f.forecast
            for j, z in enumerate(f.zone_ids):
                pred = Prediction(
                    zone=z,
                    model=p.model,
                    run=p.run,
                    horizon=p.horizon,
                    expected=p.expected[j],
                    lower=p.lower[j],
                    upper=p.upper[j],
                    observed_through=p.observed_through,
                )
                yield event("forecast-" + p.run, issue, f"{p.model}:{horizon}:{z}", pred)
        if f.traffic_start:
            for reading in f.traffic:
                yield event(
                    "nyc-dot-" + self.sources["traffic"], f.traffic_start, reading.link, reading
                )
        midnight = f.issue.time() == time.min
        if midnight:
            for rain in f.weather:
                day = datetime.combine(rain.day, time.min, NY)
                yield event("noaa-" + self.sources["weather"], day, rain.gauge, rain)
        if f.vehicle:
            yield event("simulated-" + f.vehicle.path, issue, f.vehicle.vehicle, f.vehicle)
        for warn in f.warnings:
            if warn.code != "missing-gauge" or midnight:
                yield event("quality", issue, f"{warn.code}:{warn.entity}", warn)
