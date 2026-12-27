"""Validate user preferences, hard exclusions and optional cost assumptions."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from geomind.geospatial.population import BOROUGHS
from geomind.sites.types import PROFILES, criteria_for

Site = Annotated[int, Field(gt=0)]
Money = Annotated[float, Field(ge=0, le=1.0e9)]
Priority = Annotated[float, Field(ge=0, le=100)]
Pair = Annotated[float, Field(gt=0, le=9)]


class Screen(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, str_strip_whitespace=True)

    business: str = Field("restaurant", min_length=1, max_length=30)
    minutes: int = Field(10, ge=3, le=45)
    areas: list[str] = Field(default_factory=list, max_length=5)
    include: list[Site] = Field(default_factory=list, max_length=40)
    exclude: list[Site] = Field(default_factory=list, max_length=40)
    method: Literal["topsis", "weighted"] = "topsis"
    weights: dict[str, Priority] = Field(default_factory=dict, max_length=11)
    pairwise: list[Annotated[list[Pair], Field(min_length=1, max_length=11)]] | None = Field(
        None, max_length=11
    )
    monthly_costs: dict[Site, Money] = Field(default_factory=dict, max_length=40)

    @model_validator(mode="after")
    def check(self) -> "Screen":
        if self.business not in PROFILES or set(self.areas) - set(BOROUGHS.values()):
            raise ValueError("Unknown service or borough")
        for selection in (self.areas, self.include, self.exclude):
            if len(selection) != len(set(selection)):
                raise ValueError("Specify each area or site once")
        if set(self.include) & set(self.exclude):
            raise ValueError("Conflicting locations")
        allowed = set(criteria_for(self.business))
        if self.monthly_costs:
            allowed.add("rent")
        if set(self.weights) - allowed:
            raise ValueError("Unknown criterion or missing commercial cost scenario")
        if self.pairwise is not None and (
            self.weights
            or len(self.pairwise) != len(allowed)
            or any(len(row) != len(allowed) for row in self.pairwise)
        ):
            raise ValueError(
                "Choose weights or a complete pairwise matrix in published criterion order"
            )
        return self


class Allocation(Screen):
    objective: Literal["max_cover", "p_median"] = "max_cover"
    p: int = Field(2, ge=1, le=3)
    fixed: list[Site] = Field(default_factory=list, max_length=3)
    include_existing: bool = True
    monthly_budget: Money | None = None

    @model_validator(mode="after")
    def permitted(self) -> "Allocation":
        if len(set(self.fixed)) != len(self.fixed) or len(self.fixed) > self.p:
            raise ValueError("Too many or duplicate required sites")
        if self.monthly_budget is not None and not self.monthly_costs:
            raise ValueError(
                "Supply a monthly cost for every eligible site before setting a budget"
            )
        return self
