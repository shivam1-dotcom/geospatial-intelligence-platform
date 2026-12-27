"""Compare access with and without one to three new facilities on identical support."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, model_validator

from geomind.geospatial.population import BOROUGHS
from geomind.io import checksum, fingerprint
from geomind.sites.contracts import Allocation, Money, Screen, Site
from geomind.sites.service import Sites, accessible, compressed
from geomind.sites.types import PROFILES


class Expansion(BaseModel):
    """Add exactly p sites. A search-area restriction never filters out residents."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    business: Literal["hospital", "hub", "charging"]
    minutes: int = Field(10, ge=3, le=45)
    p: int = Field(1, ge=1, le=3)
    areas: list[str] = Field(default_factory=list, max_length=5)
    fixed: list[Site] = Field(default_factory=list, max_length=3)
    objective: Literal["max_cover", "p_median"] = "max_cover"
    unit_cost: Money | None = None
    monthly_costs: dict[Site, Money] = Field(default_factory=dict, max_length=40)
    monthly_budget: Money | None = None
    delay_factor: float = Field(1.25, ge=1, le=3)

    @model_validator(mode="after")
    def check(self) -> "Expansion":
        if len(set(self.fixed)) != len(self.fixed) or len(self.fixed) > self.p:
            raise ValueError("Required sites must be distinct and fit the selected count")
        if len(set(self.areas)) != len(self.areas) or set(self.areas) - set(BOROUGHS.values()):
            raise ValueError("Choose distinct NYC boroughs")
        if self.monthly_budget is not None and self.unit_cost is None and not self.monthly_costs:
            raise ValueError("A budget needs explicit monthly costs")
        return self

    def allocate(self, sites: Sites) -> Allocation:
        base = Screen(pairwise=None, business=self.business, areas=self.areas, minutes=self.minutes)
        eligible = sites.eligibility(base)
        if set(self.monthly_costs) - set(eligible):
            raise ValueError("Cost overrides must refer to eligible sites")
        amounts = {} if self.unit_cost is None else dict.fromkeys(eligible, self.unit_cost)
        return Allocation(
            pairwise=None,
            business=self.business,
            areas=self.areas,
            minutes=self.minutes,
            p=self.p,
            objective=self.objective,
            fixed=self.fixed,
            include_existing=True,
            monthly_costs={**amounts, **self.monthly_costs},
            monthly_budget=self.monthly_budget,
        )


class Reach(BaseModel):
    within: float
    outside: float
    share: float
    mean_minutes: float


class Change(BaseModel):
    population: float
    baseline: Reach
    scenario: Reach
    gained: float
    saved_minutes_per_person: float


class Candidate(BaseModel):
    id: int
    name: str
    area: str
    zone: int
    point: tuple[float, float]
    unique_gain: float


class Result(BaseModel):
    city: Change
    boroughs: dict[str, Change]
    delayed: Change
    proposed: list[Candidate]
    overlap: float
    monthly_cost: float | None
    sets_evaluated: int
    admissible_sets: int


class Study(BaseModel):
    id: str
    request: Expansion
    archive: str
    census: str
    eligible: int
    feasible: bool
    result: Result | None
    reason: str | None
    direction: Literal["inbound", "outbound"]
    mapped_peers: int
    reference_junctions: int
    unsupported_people: float
    assumptions: list[str]
    sources: list[str]
    license: str


@lru_cache(maxsize=3)
def _boroughs(path: Path, expected: str) -> np.ndarray:
    if checksum(path) != expected:
        raise ValueError("Inconsistent census boundaries")
    features = compressed(path)["features"]
    names = np.array([f["properties"]["borough"] for f in features])
    if set(names) != set(BOROUGHS.values()):
        raise ValueError("Invalid census geography")
    names.flags.writeable = False
    return names


def _change(before: np.ndarray, after: np.ndarray, people: np.ndarray, minutes: int) -> Change:
    if (after > before).any() or not people.size:
        raise ValueError("Expansion must preserve existing service and population")
    base = Reach(**accessible(before, people, minutes))
    scenario = Reach(**accessible(after, people, minutes))
    return Change(
        population=float(people.sum()),
        baseline=base,
        scenario=scenario,
        gained=float(people[(before > 60 * minutes) & (after <= 60 * minutes)].sum()),
        saved_minutes_per_person=base.mean_minutes - scenario.mean_minutes,
    )


def _evaluate(sites: Sites, req: Expansion, plan: dict) -> Result:
    best = plan["best"]
    ids = best["ids"]
    threshold = req.minutes * 60
    before = sites.existing[req.business].astype("float64")
    times = sites.matrix(req.business)[[sites.ids[k] for k in ids]].astype("float64")
    after = np.minimum(before, times.min(axis=0))
    increment = (times <= threshold) & (before > threshold)
    new_sites = increment.sum(axis=0)
    people = sites.volume
    city = _change(before, after, people, req.minutes)
    if not np.isclose(city.gained, best["newly_covered"], rtol=1e-9, atol=1e-6):
        raise ValueError("New coverage failed allocation cross-check")
    # Freeze the chosen sites and apply an identical slowdown to both networks.
    delayed = _change(before * req.delay_factor, after * req.delay_factor, people, req.minutes)
    tracts = _boroughs(
        sites.census / "land.geojson.gz", sites.demographics["files"]["land.geojson.gz"]
    )
    homes = tracts[sites.tract[sites.valid]]
    boroughs = {}
    for borough in BOROUGHS.values():
        mask = homes == borough
        boroughs[borough] = _change(before[mask], after[mask], people[mask], req.minutes)
    picks = [
        Candidate(
            **sites.candidates[sites.ids[k]],
            unique_gain=float(people[increment[j] & (new_sites == 1)].sum()),
        )
        for j, k in enumerate(ids)
    ]
    overlap = float(people[new_sites >= 2].sum())
    if not np.allclose(
        [sum(b.gained for b in boroughs.values()), sum(s.unique_gain for s in picks) + overlap],
        city.gained,
        rtol=1e-9,
        atol=1e-6,
    ):
        raise ValueError("Coverage decompositions disagree")
    return Result(
        city=city,
        boroughs=boroughs,
        delayed=delayed,
        proposed=picks,
        overlap=overlap,
        monthly_cost=best["monthly_cost"],
        sets_evaluated=plan["sets_evaluated"],
        admissible_sets=plan["admissible_sets"],
    )


def compare(sites: Sites, request: Expansion) -> Study:
    plan = sites.allocate(request.allocate(sites))
    meta = sites.meta
    profile = PROFILES[request.business]
    peers = meta["peer_counts"][request.business]
    return Study(
        id=fingerprint(["expansion-v1", plan["id"], request.model_dump(mode="json")]),
        request=request,
        archive=meta["id"],
        census=meta["census"],
        eligible=plan["eligible"],
        feasible=plan["feasible"],
        reason=plan.get("reason"),
        result=_evaluate(sites, request, plan) if plan["feasible"] else None,
        mapped_peers=peers["mapped"],
        reference_junctions=peers["junctions"],
        direction="inbound" if profile.inbound else "outbound",
        unsupported_people=meta["support"]["unconnected_people"],
        assumptions=[
            profile.qualification,
            meta["notice"],
            "Add sites to the mapped peer network. Count residents once using their fastest drive. Ignore queues and service capacity.",
            "Candidate boroughs restrict additions only. Compare the same supported population across the city.",
            "In the delay test, multiply all road times in both networks by the chosen factor. Keep the sites fixed.",
            "Monthly costs are supplied scenarios in USD. No costs are inferred from census rents.",
        ],
        sources=[meta["acs"], meta["attribution"], "Road and place snapshot " + meta["as_of"]],
        license=meta["license"],
    )
