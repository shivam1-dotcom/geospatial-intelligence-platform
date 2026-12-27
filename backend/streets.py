"""Bound CPU-heavy routing jobs and keep the reference dashboard usable without OSM."""

import threading
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query

from geomind.transport.contracts import Directions, Isochrone, Nearest, Tour
from geomind.transport.service import RoadRequest, Streets


def routes(path: Path, traffic: Path | None = None, *, shared: Streets | None = None) -> APIRouter:
    api = APIRouter(prefix="/routes", tags=["Routing"])
    service = shared or Streets(path, traffic)
    slot = threading.BoundedSemaphore(1)

    def run(job: RoadRequest) -> dict:
        if not slot.acquire(timeout=1.5):
            raise HTTPException(
                429, "Street engine busy. Retry shortly.", headers={"Retry-After": "2"}
            )
        try:
            return service.execute(job)
        except FileNotFoundError as exc:
            raise HTTPException(
                503, "Street data missing. Run geomind spatial build-streets."
            ) from exc
        finally:
            slot.release()

    @api.get("/context")
    def context() -> dict:
        """Road vintage, topology counts, available facility tags and license."""
        return service.metadata()

    @api.post("/directions")
    def directions(request: Directions) -> dict:
        """Best legal path for modeled costs with optional heuristic alternatives."""
        return run(request)

    @api.get("/labels")
    def labels(
        lon: float = Query(ge=-180, le=180),
        lat: float = Query(ge=-90, le=90),
        zoom: int = Query(ge=12, le=17),
    ) -> list[dict]:
        """Street label anchors visible near a snapped viewport centre."""
        if not slot.acquire(timeout=0.5):
            return []
        try:
            return service.net.labels(lon, lat, zoom)
        except FileNotFoundError:
            return []
        finally:
            slot.release()

    @api.post("/nearest")
    def nearest(request: Nearest) -> dict:
        """Closest eligible facilities by driving cost to their snapped junctions."""
        return run(request)

    @api.post("/isochrone")
    def contour(request: Isochrone) -> dict:
        """Union of H3 cells containing one or more reachable junctions."""
        return run(request)

    @api.post("/tour")
    def tour(request: Tour) -> dict:
        """Compare a constrained OR-Tools tour to seeded random, nearest and greedy assignment."""
        return run(request)

    return api
