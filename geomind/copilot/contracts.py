"""Bounded chat state and response evidence. Prior answers are never executable inputs."""

from datetime import date
from enum import StrEnum
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

Horizon = Literal[15, 30, 60]
Model = Literal["previous", "day", "week", "average", "poisson", "lightgbm", "xgboost", "stgcn"]
Business = Literal[
    "restaurant", "cafe", "retail", "warehouse", "hub", "charging", "hospital", "pharmacy"
]
Borough = Literal["Manhattan", "Brooklyn", "Queens", "Bronx", "Staten Island", "EWR"]
Zone = Annotated[int, Field(ge=1, le=263, strict=True)]
Point = tuple[float, float]


class Intent(StrEnum):
    STATS = "statistics"
    COMPARE = "compare"
    FORECAST = "forecast"
    EXPLAIN = "explain"
    MAP = "map"
    SPATIAL = "spatial"
    ROUTE = "route"
    HOTSPOTS = "hotspots"
    FLEET = "fleet"
    SITE = "sites"
    ACCESS = "access"
    IMAGERY = "imagery"
    REPORT = "report"
    REVIEWS = "reviews"
    POPULATION = "population"
    HELP = "help"


class Tool(StrEnum):
    SQL = "query_spatial_database"
    STATS = "get_zone_statistics"
    COMPARE = "compare_locations"
    MAP = "create_map_layer"
    FORECAST = "get_demand_forecast"
    ROUTE = "calculate_travel_time"
    HOTSPOTS = "identify_hotspots"
    FLEET = "optimize_vehicle_allocation"
    SITE = "recommend_business_locations"
    IMAGERY = "analyse_satellite_changes"
    EXPLAIN = "retrieve_model_explanations"
    REPORT = "generate_analytical_report"
    ACCESS = "evaluate_accessibility"
    REVIEWS = "review_anomalies"
    POPULATION = "estimate_population"
    METADATA = "retrieve_spatial_metadata"
    PROPOSE = "propose_intent"


PRIMARY = {
    Intent.STATS: Tool.STATS,
    Intent.COMPARE: Tool.COMPARE,
    Intent.FORECAST: Tool.FORECAST,
    Intent.EXPLAIN: Tool.EXPLAIN,
    Intent.MAP: Tool.MAP,
    Intent.SPATIAL: Tool.SQL,
    Intent.ROUTE: Tool.ROUTE,
    Intent.HOTSPOTS: Tool.HOTSPOTS,
    Intent.FLEET: Tool.FLEET,
    Intent.SITE: Tool.SITE,
    Intent.ACCESS: Tool.ACCESS,
    Intent.IMAGERY: Tool.IMAGERY,
    Intent.REPORT: Tool.REPORT,
    Intent.REVIEWS: Tool.REVIEWS,
    Intent.POPULATION: Tool.POPULATION,
    Intent.HELP: Tool.METADATA,
}


class Structured(BaseModel):
    model_config = ConfigDict(
        extra="forbid", frozen=True, allow_inf_nan=False, str_strip_whitespace=True
    )


class Area(Structured):
    ids: tuple[Zone, ...] = Field(default=(), max_length=263)
    boroughs: tuple[Borough, ...] = Field(default=(), max_length=6)
    points: tuple[Point, ...] = Field(default=(), max_length=2)

    @model_validator(mode="after")
    def clean(self) -> Self:
        if len(self.ids) != len(set(self.ids)) or len(self.boroughs) != len(set(self.boroughs)):
            raise ValueError("Repeated location")
        if any(not (-75 <= x <= -73 and 40 <= y <= 41.5) for x, y in self.points):
            raise ValueError("Coordinates outside the NYC study region")
        return self


class Context(Structured):
    intent: Intent
    area: Area = Area()
    first: date | None = None
    last: date | None = None
    index: int | None = Field(default=None, ge=0, le=1000000)
    horizon: Horizon = 60
    model: Model | None = None
    limit: int = Field(default=5, ge=1, le=30)
    business: Business | None = None
    minutes: int = Field(default=10, ge=3, le=45)
    radius_m: float | None = Field(default=None, gt=0, le=100000)
    vehicles: int | None = Field(default=None, ge=1, le=20000)
    additional: bool = False
    breakdown: Literal["total", "zones", "boroughs", "weekparts", "days"] = "total"
    spatial: Literal["contains", "nearby"] = "nearby"
    cold: bool = False
    spike: bool = False
    route_metric: Literal["time", "distance"] = "time"
    avoid_motorways: bool = False
    part: Literal["weekday", "weekend"] | None = None
    theme: Literal["vegetation", "built", "cover", "ndvi"] = "vegetation"
    regional: bool = False
    direction: Literal["both", "up", "down"] = "both"
    metric: Literal["pickups", "forecast", "population"] = "pickups"

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if sum(map(bool, (self.area.ids, self.area.boroughs, self.area.points))) > 1:
            raise ValueError("Choose a single geography type")
        if (self.first is None) != (self.last is None) or (
            self.first and self.last and self.last < self.first
        ):
            raise ValueError("Use a complete, ordered period")
        return self


class Chat(Structured):
    message: str = Field(min_length=2, max_length=700)
    previous: Context | None = None
    selected: tuple[Zone, ...] = Field(default=(), max_length=263)
    index: int | None = Field(default=None, ge=0, le=1000000)
    horizon: Horizon = 60
    model: Model | None = None
    use_model: bool = False

    @model_validator(mode="after")
    def unique(self) -> Self:
        if len(self.selected) != len(set(self.selected)):
            raise ValueError("Repeated zone in the selection")
        if any(ord(c) < 32 and c not in "\r\n\t" for c in self.message):
            raise ValueError("Unreadable input")
        return self


class Call(Structured):
    tool: Tool
    parameters: dict
    outcome: str


class Citation(Structured):
    source: str
    url: str
    period: str
    area: str
    version: str


class Metric(Structured):
    label: str
    value: float | None
    unit: str
    digits: int = Field(default=1, ge=0, le=6)


class Bar(Structured):
    label: str
    value: float | None
    secondary: float | None = None
    zone_id: Zone | None = None


class Chart(Structured):
    title: str
    unit: str
    primary: str
    secondary: str | None = None
    bars: list[Bar] = Field(max_length=32)


class Mark(Structured):
    id: str
    label: str
    value: float | None
    point: Point | None = None
    zone_id: Zone | None = None
    tract: int | None = None
    detail: str = ""


class Layer(Structured):
    title: str
    unit: str
    marks: list[Mark] = Field(max_length=2500)
    line: list[Point] | None = Field(default=None, max_length=20000)
    imagery: str | None = None
    imagery_next: str | None = None
    bounds: tuple[float, float, float, float] | None = None
    credit: str | None = None


class Result(Structured):
    status: Literal["answered", "unsupported", "clarify", "unavailable"]
    title: str
    message: str
    evidence: Literal[
        "observation", "forecast", "simulation", "screening", "analysis", "metadata", "unavailable"
    ]
    scope: str
    period: str
    uncertainty: str
    assumptions: tuple[str, ...] = ()
    model: str | None = None
    metrics: list[Metric] = Field(default_factory=list)
    chart: Chart | None = None
    layer: Layer | None = None
    calls: list[Call] = Field(default_factory=list)
    sources: list[Citation] = Field(default_factory=list)
    detail: dict = Field(default_factory=dict)
    context: Context | None = None
    references: list[dict] = Field(default_factory=list)
    engine: str = "deterministic"
    primary: Tool | None = None
    id: str = ""

    @model_validator(mode="after")
    def grounded(self) -> Self:
        if self.status == "answered" and (
            not self.calls
            or not self.sources
            or not self.context
            or not self.scope
            or not self.period
            or not self.uncertainty
            or self.evidence == "unavailable"
        ):
            raise ValueError("Substantive answers require provenance and an analytical step")
        if self.status != "answered" and (self.chart or self.layer or self.metrics or self.detail):
            raise ValueError("An unsolved question cannot return a quantitative result")
        return self


class Decline(Exception):
    def __init__(self, message: str, *, clarify: bool = False):
        self.clarify = clarify
        super().__init__(message)
