"""Offline street analysis. Portable between API, CLI and benchmark requests."""

import time
from functools import cached_property, lru_cache
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from geomind.traffic.corridors import Crosswalk

from geomind.io import fingerprint, read_json
from geomind.transport.access import Facilities, catchment
from geomind.transport.contracts import Directions, Isochrone, Nearest, Tour
from geomind.transport.matrix import MatrixRouter
from geomind.transport.network import Network
from geomind.transport.search import alternatives, describe, search
from geomind.transport.tours import solve_tour

RoadRequest = Directions | Isochrone | Nearest | Tour
MODELS: dict[str, type[RoadRequest]] = {
    "directions": Directions,
    "isochrone": Isochrone,
    "nearest": Nearest,
    "tour": Tour,
}
NOTICE = "Historical OSM driving estimate. Class speeds and user scenarios only. No live traffic or off-network time. For analysis only."


class Streets:
    def __init__(self, path: Path, traffic: Path | None = None):
        self.path = path
        self.traffic = traffic or path.parent / "traffic"
        # Cache by category per database instance, avoid loading POIs until requested.
        self.facility = lru_cache(maxsize=4)(self._facilities)

    def metadata(self) -> dict:
        manifest = self.path / "network.json"
        if not manifest.is_file():
            return {"available": False}
        obs = self.path / "observations.json"
        join = self.path / "corridors.json"
        info = None
        if join.is_file() and (self.traffic / "manifest.json").is_file():
            audit = read_json(join)
            study = read_json(self.traffic / "manifest.json")
            if study["id"] == audit["traffic"] and read_json(manifest)["id"] == audit["network"]:
                info = {
                    "id": audit["id"],
                    "arcs": audit["arcs"],
                    "sensors": audit["status"]["associated"],
                    "start": study["start"],
                    "steps": study["steps"],
                    "notice": audit["notice"],
                }
        return {
            "available": True,
            **read_json(manifest),
            "categories": read_json(obs)["places"] if obs.is_file() else {},
            "traffic": info,
            "notice": NOTICE,
        }

    @cached_property
    def net(self) -> Network:
        return Network(self.path)

    @cached_property
    def crosswalk(self) -> "Crosswalk":
        from geomind.traffic.corridors import Crosswalk

        return Crosswalk(self.path, self.traffic, self.net)

    @cached_property
    def router(self) -> MatrixRouter:
        return MatrixRouter(self.net)

    def _facilities(self, category: str) -> Facilities:
        return Facilities(self.net, self.path, category)

    def execute(self, req: RoadRequest) -> dict:
        tic = time.perf_counter()
        net = self.net
        notice = NOTICE
        identity = [net.meta["id"], req.model_dump(mode="json", exclude_none=True)]
        if isinstance(req, Tour):
            result = solve_tour(self.router, req)
        else:
            scenario = req.scenario.apply(net)
            origin, d1 = net.snap(req.start)
            result = {"start": {"point": net.xy(origin), "offset_m": round(d1, 1)}}
            if isinstance(req, Directions):
                end, d2 = net.snap(req.end)
                change = None
                if req.traffic_interval is not None:
                    try:
                        change, profile = self.crosswalk.adjust(scenario, req.traffic_interval)
                    except FileNotFoundError as exc:
                        raise ValueError(
                            "Run geomind spatial link-traffic to enable the DOT scenario"
                        ) from exc
                    baseline = search(net, origin, end, scenario, req.algorithm)
                    profile["unadjusted_choice"] = change.coverage(baseline)
                    notice = profile["notice"]
                    identity.append(profile["id"])
                    scenario = change.cost
                    result["traffic"] = profile
                paths = alternatives(net, origin, end, scenario, req.algorithm, req.count)
                result["end"] = {"point": net.xy(end), "offset_m": round(d2, 1)}
                result["routes"] = [describe(net, p, scenario) for p in paths]
                if change is not None:
                    for path, description in zip(paths, result["routes"], strict=True):
                        description["traffic"] = change.relative_to(
                            path, result["traffic"]["unadjusted_choice"]
                        )
            elif isinstance(req, Nearest):
                result.update(
                    self.facility(req.category).nearest(self.router, origin, scenario, req.count)
                )
            else:
                result.update(catchment(self.router, origin, scenario, req.minutes, req.resolution))
        return {
            **result,
            "network": net.meta["id"],
            "as_of": net.meta["as_of"],
            "request_id": fingerprint(identity),
            "metric": req.scenario.metric,
            "ms": round((time.perf_counter() - tic) * 1000, 3),
            "notice": notice,
            "attribution": net.meta["attribution"],
            "license": net.meta["license"],
        }
