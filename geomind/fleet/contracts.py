from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Policy = Literal["stay", "uniform", "historical", "forecast", "robust"]
POLICIES: tuple[Policy, ...] = ("stay", "uniform", "historical", "forecast", "robust")


class Constraints(BaseModel):
    """All distances and times are planning assumptions unless a matrix is supplied."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    vehicles: int = Field(default=1500, ge=1, le=20000)
    max_km: float = Field(default=8, ge=0, le=60)
    speed_kmh: float = Field(default=20, ge=1, le=120)
    detour: float = Field(default=1.3, ge=1, le=3)
    travel_limit_min: float = Field(default=15, ge=0, le=60)
    capacity: int = Field(default=2, ge=1, le=10)
    minimum: int = Field(default=0, ge=0, le=500)
    maximum: int | None = Field(default=None, ge=1, le=20000)
    risk: float = Field(default=0.35, ge=0, le=1)
    km_cost: float = Field(default=0.65, ge=0, le=30)
    minute_cost: float = Field(default=0.18, ge=0, le=10)
    shortage_cost: float = Field(default=12, gt=0, le=500)
    budget: float | None = Field(default=None, ge=0, le=1e7)
    current: dict[int, int] | None = None
    closed_zones: list[int] = Field(default_factory=list, max_length=263)

    @model_validator(mode="after")
    def feasible_shape(self) -> "Constraints":
        if self.maximum is not None and self.minimum > self.maximum:
            raise ValueError("Minimum coverage exceeds maximum")
        if self.current is not None and (
            min(self.current.values(), default=0) < 0 or sum(self.current.values()) != self.vehicles
        ):
            raise ValueError("Current positions must be nonnegative and sum to the fleet")
        return self


class Scenario(Constraints):
    reference_vehicles: int | None = Field(default=None, ge=1, le=20000)
    index: int = Field(ge=0)
    horizon: Literal[15, 30, 60] = 60
    model: str | None = Field(default=None, max_length=40)
    policy: Policy = "robust"
    seed: int = Field(default=42, ge=0, le=2**32 - 1)
    volume_multiplier: float = Field(default=1.0, ge=0.1, le=3.0)
    slowdown: float = Field(default=1.0, ge=1, le=4)
    event_zone: int | None = None
    event_extra: float = Field(default=0.0, ge=0, le=5)
    duration_cv: float = Field(default=0.35, ge=0, le=1.5)

    @model_validator(mode="after")
    def event(self) -> "Scenario":
        if self.current is not None and self.reference_vehicles not in (None, self.vehicles):
            raise ValueError("Changing the reference fleet requires automatic starting stock")
        if self.event_extra > 0 and self.event_zone is None:
            raise ValueError("Select an event zone")
        return self
