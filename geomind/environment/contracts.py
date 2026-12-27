"""Distinct queries for incompatible time axes and sources."""

from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Area(Request):
    borough: Literal["NYC", "Bronx", "Brooklyn", "Manhattan", "Queens", "Staten Island"] = "NYC"


class Heat(Area):
    layer: Literal["heat"] = "heat"
    year: Literal[2018, 2023, 2024] = 2023
    qa: Literal[3, 4, 5] = 4
    cutoff_c: float = Field(35, ge=20, le=50, multiple_of=0.5)
    offset_c: float = Field(2, ge=-5, le=5, multiple_of=0.5)


class Air(Area):
    layer: Literal["air"] = "air"
    day: date = Field(ge=date(2023, 1, 1), le=date(2024, 12, 31))
    method: Literal["selected", "nearest", "idw_1", "idw_2", "idw_3", "ordinary_kriging"] = (
        "selected"
    )


class Rain(Request):
    layer: Literal["rain"] = "rain"
    day: date = Field(ge=date(2023, 1, 1), le=date(2025, 12, 31))


class Terrain(Area):
    layer: Literal["terrain"] = "terrain"
    threshold: int = Field(75, ge=0, le=100, multiple_of=5)
    cohort: Literal["full_2024", "2024", "2023"] = "full_2024"
    sites: Literal["all", "tidal", "non_tidal"] = "all"


class Parks(Area):
    layer: Literal["parks"] = "parks"
    radius_m: Literal[300, 500, 800, 1000, 1500] = 500
    residential_only: bool = False


Study = Annotated[Heat | Air | Rain | Terrain | Parks, Field(discriminator="layer")]
