"""Routing requests. All locations use GeoJSON longitude first, time is in seconds."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from geomind.transport.network import Network
from geomind.transport.search import Algorithm, Costs, Metric, costs

Lon = Annotated[float, Field(ge=-180, le=180)]
Lat = Annotated[float, Field(ge=-90, le=90)]
Point = tuple[Lon, Lat]
Name = Annotated[str, Field(min_length=1, max_length=64)]
Way = Annotated[int, Field(gt=0)]
Time = Annotated[int, Field(ge=0, le=172800)]


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, str_strip_whitespace=True)


class Scenario(Request):
    metric: Metric = "time"
    avoid_motorways: bool = False
    closed: list[Way] = Field(default_factory=list, max_length=32)
    delays: dict[Way, Annotated[float, Field(ge=1, le=20)]] = Field(
        default_factory=dict, max_length=32
    )

    def apply(self, net: Network) -> Costs:
        return costs(net, **self.model_dump())


class Directions(Request):
    start: Point
    end: Point
    algorithm: Algorithm = "astar"
    count: int = Field(1, ge=1, le=3)
    traffic_interval: int | None = Field(
        None,
        ge=0,
        description="Last completed 15-minute DOT interval in the traffic replay. Optional time-cost scenario.",
    )
    scenario: Scenario = Field(default_factory=Scenario)


class Isochrone(Request):
    start: Point
    minutes: int = Field(10, ge=1, le=60)
    resolution: Literal[8, 9, 10] = 9
    scenario: Scenario = Field(default_factory=Scenario)


class Nearest(Request):
    start: Point
    category: Name = "fuel"
    count: int = Field(3, ge=1, le=5)
    scenario: Scenario = Field(default_factory=Scenario)


class Stop(Request):
    id: Name
    point: Point
    units: int = Field(1, ge=0, le=100000)
    delivery_of: Name | None = None
    service_s: int = Field(0, ge=0, le=86400)
    open_s: Time = 0
    close_s: Time = 172800

    @model_validator(mode="after")
    def check_window(self) -> "Stop":
        if self.close_s < self.open_s:
            raise ValueError("Stop closes before it opens")
        return self

    @property
    def change(self) -> int:
        return -self.units if self.delivery_of else self.units


class Vehicle(Request):
    id: Name
    start: Point
    end: Point | None = None
    available: bool = True
    capacity: int = Field(1000, ge=1, le=100000)
    start_s: int = Field(0, ge=0, le=86400)
    max_time_s: int = Field(8 * 3600, ge=1, le=86400)
    max_distance_m: int = Field(250000, ge=1, le=2000000)


class Tour(Request):
    stops: list[Stop] = Field(min_length=1, max_length=24)
    vehicles: list[Vehicle] = Field(min_length=1, max_length=8)
    scenario: Scenario = Field(default_factory=Scenario)
    seed: int = Field(42, ge=0, le=2147483647)
    budget_ms: int = Field(500, ge=20, le=5000)

    @model_validator(mode="after")
    def check_ids(self) -> "Tour":
        by_id = {s.id: s for s in self.stops}
        if len(by_id) != len(self.stops) or len({v.id for v in self.vehicles}) != len(
            self.vehicles
        ):
            raise ValueError("Use unique stop and vehicle names")
        if not any(v.available for v in self.vehicles):
            raise ValueError("No available vehicle")
        paired: set[str] = set()
        for stop in self.stops:
            if not stop.delivery_of:
                continue
            source = by_id.get(stop.delivery_of)
            if (
                not source
                or source.delivery_of
                or source.units != stop.units
                or not stop.units
                or source.id in paired
            ):
                raise ValueError(
                    "Each delivery needs its own pickup with the same positive quantity"
                )
            paired.add(source.id)
        return self

    @property
    def fleet(self) -> list[Vehicle]:
        return [v for v in self.vehicles if v.available]

    @property
    def pairs(self) -> dict[int, int]:
        order = {s.id: i for i, s in enumerate(self.stops)}
        return {order[s.delivery_of]: i for i, s in enumerate(self.stops) if s.delivery_of}
