"""Compile one validated analytical operation into a bounded, parameterized SELECT."""

from dataclasses import dataclass
from datetime import date
from math import isfinite
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StrictInt, model_validator

from geomind.io import fingerprint

Dialect = Literal["duckdb", "postgis"]
Group = Literal["total", "zones", "boroughs", "weekparts", "days", "contains", "nearby"]
MAX_ROWS = 300
TIMEOUT_MS = 2500


class Question(BaseModel):
    """The sole input to the SQL generator. No SQL, column, expression or table fields."""

    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)
    group: Group
    dataset: str = Field(pattern=r"^[0-9a-f]{16}$")
    zones: tuple[StrictInt, ...] = Field(min_length=1, max_length=263)
    start: date | None = None
    stop: date | None = None
    point: tuple[float, float] | None = None
    radius_m: float | None = Field(default=None, gt=0, le=100_000)
    limit: int = Field(default=10, ge=1, le=MAX_ROWS, strict=True)

    @model_validator(mode="after")
    def scope(self) -> Self:
        if len(set(self.zones)) != len(self.zones) or not all(1 <= k <= 263 for k in self.zones):
            raise ValueError("Unknown or repeated taxi zone")
        if self.group in ("contains", "nearby"):
            if self.point is None or self.start is not None or self.stop is not None:
                raise ValueError("Spatial lookup needs one point and no trip dates")
            x, y = self.point
            if not (-75 <= x <= -73 and 40 <= y <= 41.5 and isfinite(x) and isfinite(y)):
                raise ValueError("Provide a longitude and latitude near New York City")
            if self.group == "contains" and self.radius_m is not None:
                raise ValueError("A point containment query has no distance filter")
        else:
            if self.point is not None or self.radius_m is not None:
                raise ValueError("Resolve spatial selection before aggregating pickups")
            if not self.start or not self.stop or not 0 < (self.stop - self.start).days <= 366:
                raise ValueError("Provide an ordered half-open period of at most one year")
        return self


@dataclass(frozen=True)
class Statement:
    dialect: Dialect
    text: str
    parameters: tuple

    @property
    def signature(self) -> str:
        return fingerprint((self.dialect, self.text))

    def bindings(self) -> list:
        return [list(v) if isinstance(v, tuple) else v for v in self.parameters]

    def describe(self) -> dict:
        return {
            "engine": self.dialect,
            "template": self.signature,
            "sql": self.text,
            "parameters": [v.isoformat() if isinstance(v, date) else v for v in self.bindings()],
            "timeout_ms": TIMEOUT_MS,
            "row_cap": MAX_ROWS,
        }


# The only structural choices accepted by the compiler.
GROUPS = {
    "total": ("", "", "pickups DESC NULLS LAST"),
    "zones": (
        "z.zone_id, z.name, z.borough, ",
        "GROUP BY z.zone_id,z.name,z.borough",
        "pickups DESC NULLS LAST, z.zone_id",
    ),
    "boroughs": ("z.borough, ", "GROUP BY z.borough", "pickups DESC NULLS LAST, z.borough"),
    "weekparts": ("d.is_weekend, ", "GROUP BY d.is_weekend", "d.is_weekend"),
    "days": ("d.local_day, ", "GROUP BY d.local_day", "d.local_day"),
}


def aggregate(q: Question) -> tuple[str, tuple]:
    head, group, sort = GROUPS[q.group]
    text = f"""SELECT {head}COUNT(DISTINCT d.local_day)::INTEGER AS days,
COUNT(DISTINCT z.zone_id)::INTEGER AS locations,
SUM(d.covered_bins)::BIGINT AS observed, SUM(d.expected_bins)::BIGINT AS expected,
CASE WHEN SUM(d.covered_bins)=SUM(d.expected_bins)
     THEN SUM(d.recorded)::BIGINT END AS pickups
FROM geo.analytics_days AS d
JOIN geo.analytics_zones AS z ON d.zone_id=z.zone_id
WHERE d.dataset_id=? AND d.local_day>=? AND d.local_day<?
  AND z.zone_id=ANY(?::SMALLINT[])
{group}
ORDER BY {sort}
LIMIT ?"""
    return text, (q.dataset, q.start, q.stop, q.zones, q.limit)


def spatial(q: Question, dialect: Dialect) -> tuple[str, tuple]:
    contains = q.group == "contains"
    if q.point is None:
        raise ValueError("Missing point")
    if dialect == "postgis":
        target = (
            "public.ST_SetSRID(public.ST_MakePoint(?::double precision,?::double precision),4326)"
        )
        head = "CROSS JOIN (SELECT " + target + " AS geom) AS p"
        dist = "public.ST_Distance(z.anchor::public.geography,p.geom::public.geography)"
        covers = "public.ST_Covers(z.shape,p.geom)"
        near = "public.ST_DWithin(z.anchor::public.geography,p.geom::public.geography,?)"
    else:
        # The local table binds the exact point to precomputed Shapely/Geod predicates.
        head = "JOIN geo.point_matches AS p ON p.zone_id=z.zone_id AND p.lon=? AND p.lat=?"
        dist = "p.distance_m"
        covers = "p.covered"
        near = "p.distance_m<=?"
    params: tuple = (*q.point, q.zones)
    predicate = ""
    if contains:
        predicate = "AND " + covers
    elif q.radius_m is not None:
        predicate = "AND " + near
        params += (q.radius_m,)
    text = f"""SELECT z.zone_id,z.name,z.borough,{dist} AS distance_m
FROM geo.analytics_zones AS z
{head}
WHERE z.zone_id=ANY(?::SMALLINT[]) {predicate}
ORDER BY distance_m,z.zone_id LIMIT ?"""
    return text, (*params, q.limit)


def compile_query(q: Question, dialect: Dialect) -> Statement:
    if dialect not in ("duckdb", "postgis"):
        raise ValueError("Unsupported analytics engine")
    # Recheck even if an internal caller bypassed validation using model_copy.
    q = Question.model_validate(q.model_dump())
    text, params = aggregate(q) if q.group in GROUPS else spatial(q, dialect)
    if text.count("?") != len(params) or not text.startswith("SELECT "):
        raise ValueError("Incorrect statement shape")
    if dialect == "postgis":
        text = text.replace("?", "%s")
    return Statement(dialect, text, params)


def validate(q: Question, dialect: Dialect, proposal: Statement) -> Statement:
    """Rebuild from the typed intent. Any difference rejects the entire statement."""
    canonical = compile_query(q, dialect)
    if (
        type(proposal) is not Statement
        or proposal != canonical
        or not canonical.text.startswith("SELECT ")
        or any(token in canonical.text for token in (";", "--", "/*", "*/", "\x00"))
    ):
        raise ValueError("Only exact approved analytical statements may execute")
    # Always execute the freshly built object, never a caller-supplied subclass or bindings.
    return canonical
