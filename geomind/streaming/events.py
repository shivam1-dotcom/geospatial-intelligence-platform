"""Portable, bounded observations. No trip destinations, payment fields or rider IDs."""

import hashlib
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Literal, Self

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

WINDOW = 900
VERSION: Literal[1] = 1
Name = Annotated[str, Field(min_length=1, max_length=120, pattern=r"^[A-Za-z0-9_.:-]+$")]
Zone = Annotated[int, Field(ge=1, le=263, strict=True)]
NonNegative = Annotated[float, Field(ge=0, lt=1e9, strict=True)]
Count = Annotated[int, Field(ge=0, lt=10000000, strict=True)]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, frozen=True)


class Trip(Record):
    """One pickup from the validated silver partition."""

    kind: Literal["trip"] = "trip"
    zone: Zone


class ZoneCount(Record):
    """One complete historical quarter, grouped by origin zone."""

    kind: Literal["zone"] = "zone"
    zone: Zone
    pickups: Count
    arrivals: Count | None


class Position(Record):
    kind: Literal["vehicle"] = "vehicle"
    vehicle: Name
    simulated: Literal[True]
    lon: float = Field(ge=-75, le=-73, strict=True)
    lat: float = Field(ge=40, le=41.5, strict=True)
    path: Name


class Weather(Record):
    kind: Literal["weather"] = "weather"
    gauge: Name
    precipitation_mm: NonNegative
    # This is the date label of a daily observation. It has no intraday resolution.
    day: date


class Traffic(Record):
    kind: Literal["traffic"] = "traffic"
    link: Name
    seconds: float = Field(gt=0, le=86400, strict=True)
    speed_mph: NonNegative
    samples: int = Field(gt=0, le=10000, strict=True)


class Prediction(Record):
    kind: Literal["prediction"] = "prediction"
    zone: Zone
    model: Name
    run: Name
    horizon: Literal[15, 30, 60]
    lower: NonNegative
    expected: NonNegative
    upper: NonNegative
    observed_through: AwareDatetime

    @field_validator("observed_through")
    @classmethod
    def normalize(cls, stamp: datetime) -> datetime:
        return stamp.astimezone(UTC)

    @model_validator(mode="after")
    def ordered(self) -> Self:
        if not self.lower <= self.expected <= self.upper:
            raise ValueError("Forecast not inside its published interval")
        return self


class Review(Record):
    kind: Literal["review"] = "review"
    zone: Zone
    direction: Literal["higher", "lower"]
    method: Name
    observed: Count


class Warning(Record):
    kind: Literal["quality"] = "quality"
    code: Name
    entity: Name


Data = Annotated[
    Trip | ZoneCount | Position | Weather | Traffic | Prediction | Review | Warning,
    Field(discriminator="kind"),
]


class Event(Record):
    schema_version: Literal[1] = VERSION
    study: Name
    source: Name
    key: Name
    occurred_at: AwareDatetime
    available_at: AwareDatetime
    data: Data

    @field_validator("occurred_at", "available_at")
    @classmethod
    def utc(cls, stamp: datetime) -> datetime:
        if not 1970 <= stamp.year <= 2100:
            raise ValueError("Event timestamp outside supported deployment range")
        return stamp.astimezone(UTC)

    @model_validator(mode="after")
    def chronology(self) -> Self:
        if self.available_at < self.occurred_at:
            raise ValueError("An event cannot be available before it occurred")
        if isinstance(self.data, Prediction):
            if self.data.observed_through > self.occurred_at - timedelta(minutes=15):
                raise ValueError("Prediction violates the study embargo")
        if isinstance(self.data, (ZoneCount, Review, Traffic, Prediction)):
            if self.occurred_at.timestamp() % WINDOW:
                raise ValueError("The measurement must start at a quarter boundary")
        if (
            isinstance(self.data, (Trip, ZoneCount, Review))
            and self.available_at.timestamp() < self.window + 2 * WINDOW
        ):
            raise ValueError("Taxi quarters are delayed until 15 minutes after the bin ends")
        if isinstance(self.data, Traffic) and self.available_at < self.occurred_at + timedelta(
            minutes=15
        ):
            raise ValueError("Traffic quarter is incomplete")
        return self

    def identity(self) -> str:
        """Immutable source-local identity. A changed value at the same key is a conflict."""
        key = "|".join([self.study, self.source, self.data.kind, self.key])
        return hashlib.sha256(key.encode()).hexdigest()

    def wire(self) -> bytes:
        return self.model_dump_json().encode("utf-8")

    @property
    def window(self) -> int:
        """Inclusive left boundary in UTC seconds. Falls back correctly across clock changes."""
        return int(self.occurred_at.timestamp() // WINDOW) * WINDOW

    def measurement(self) -> tuple[str, str, float]:
        """Subject, measure and additive value. The window also records a sample count."""
        data = self.data
        if isinstance(data, (Trip, ZoneCount)):
            return str(data.zone), "pickups", float(1 if isinstance(data, Trip) else data.pickups)
        if isinstance(data, Position):
            return data.vehicle, "simulated_positions", 1.0
        if isinstance(data, Traffic):
            return data.link, "travel_seconds", data.seconds
        if isinstance(data, Weather):
            return data.gauge, "daily_precipitation_mm", data.precipitation_mm
        if isinstance(data, Prediction):
            return str(data.zone), f"expected_{data.model}_{data.horizon}_{data.run}", data.expected
        if isinstance(data, Review):
            return str(data.zone), "flag_" + data.direction, 1.0
        return data.entity, "warning_" + data.code, 1.0


def parse(payload: bytes) -> Event:
    if not 1 <= len(payload) <= 16384:
        raise ValueError("Event must be between 1 and 16384 bytes")
    return Event.model_validate_json(payload)


def unix_us(stamp: datetime) -> int:
    diff = stamp - datetime(1970, 1, 1, tzinfo=UTC)
    return (diff.days * 86400 + diff.seconds) * 1000000 + diff.microseconds
