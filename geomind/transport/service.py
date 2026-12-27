"""Offline street analysis. Portable between API, CLI and benchmark requests."""

import time
from functools import cached_property, lru_cache
from pathlib import Path

from geomind.io import fingerprint, read_json
from geomind.transport.access import Facilities, catchment
from geomind.transport.contracts import Directions, Isochrone, Nearest, Tour
from geomind.transport.matrix import MatrixRouter
from geomind.transport.network import Network
from geomind.transport.search import alternatives, describe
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
    def __init__(self, path: Path):
        self.path = path
        # Cache by category per database instance, avoid loading POIs until requested.
        self.facility = lru_cache(maxsize=4)(self._facilities)

    def metadata(self) -> dict:
        manifest = self.path / "network.json"
        if not manifest.is_file():
            return {"available": False}
        obs = self.path / "observations.json"
        return {
            "available": True,
            **read_json(manifest),
            "categories": read_json(obs)["places"] if obs.is_file() else {},
            "notice": NOTICE,
        }

    @cached_property
    def net(self) -> Network:
        return Network(self.path)

    @cached_property
    def router(self) -> MatrixRouter:
        return MatrixRouter(self.net)

    def _facilities(self, category: str) -> Facilities:
        return Facilities(self.net, self.path, category)

    def execute(self, req: RoadRequest) -> dict:
        tic = time.perf_counter()
        net = self.net
        if isinstance(req, Tour):
            result = solve_tour(self.router, req)
        else:
            scenario = req.scenario.apply(net)
            origin, d1 = net.snap(req.start)
            result = {"start": {"point": net.xy(origin), "offset_m": round(d1, 1)}}
            if isinstance(req, Directions):
                end, d2 = net.snap(req.end)
                paths = alternatives(net, origin, end, scenario, req.algorithm, req.count)
                result["end"] = {"point": net.xy(end), "offset_m": round(d2, 1)}
                result["routes"] = [describe(net, p, scenario) for p in paths]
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
            "request_id": fingerprint([net.meta["id"], req.model_dump(mode="json")]),
            "metric": req.scenario.metric,
            "ms": round((time.perf_counter() - tic) * 1000, 3),
            "notice": NOTICE,
            "attribution": net.meta["attribution"],
            "license": net.meta["license"],
        }
