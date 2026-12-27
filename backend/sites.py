"""Bounded, read-only geographic screening and population overlays."""

import gzip
import threading
from collections.abc import Callable
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from geomind.facilities import Expansion, Study, compare
from geomind.io import read_json, verify_bundle
from geomind.sites.contracts import Allocation, Screen
from geomind.sites.service import Sites


class MapQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")
    business: str = Field(min_length=1, max_length=30)
    ids: list[Annotated[int, Field(gt=0)]] = Field(min_length=1, max_length=3)
    minutes: int = Field(10, ge=3, le=45)
    include_existing: bool = False


def routes(path: Path, census: Path, *, load: Callable[[], Sites] | None = None) -> APIRouter:
    api = APIRouter(tags=["Location intelligence"])
    slot = threading.BoundedSemaphore(1)

    @lru_cache(maxsize=1)
    def service() -> Sites:
        try:
            return load() if load else Sites(path, census)
        except (ValueError, FileNotFoundError) as exc:
            raise HTTPException(
                503, "Location data missing or incompatible. Run geomind spatial build-sites."
            ) from exc

    @lru_cache(maxsize=1)
    def geo() -> dict:
        try:
            return verify_bundle(census, ("zones.json", "weights.parquet", "land.geojson.gz"))
        except (ValueError, FileNotFoundError) as exc:
            raise HTTPException(503, "Census bundle missing or incompatible.") from exc

    @api.get("/census/context")
    def context() -> dict:
        """Period, land coverage, transformations and tract support."""
        return (
            {"available": True, **geo()}
            if (census / "manifest.json").is_file()
            else {"available": False}
        )

    @api.get("/census/zones")
    def zones() -> dict:
        """Area-weighted counts and approximate 90% margins of error by taxi zone."""
        return {"meta": geo(), "zones": read_json(census / "zones.json")}

    @api.get(
        "/census/tracts",
        response_class=Response,
        responses={200: {"content": {"application/geo+json": {}}}},
    )
    def tracts(request: Request) -> Response:
        """WGS84 land polygons with 2018–2022 ACS values. Locations ordered identically to site layers."""
        data = geo()
        body = (census / "land.geojson.gz").read_bytes()
        headers = {"ETag": '"' + data["id"] + '"', "Vary": "Accept-Encoding"}
        accepts = [s.strip().lower() for s in request.headers.get("Accept-Encoding", "").split(",")]
        if "gzip" in accepts:
            headers["Content-Encoding"] = "gzip"
        else:
            body = gzip.decompress(body)
        return Response(body, media_type="application/geo+json", headers=headers)

    @api.get("/sites/context")
    def metadata() -> dict:
        """Available profiles, criteria in AHP order and service limitations."""
        return service().context() if (path / "manifest.json").is_file() else {"available": False}

    @api.post("/sites/screen")
    def screen(request: Screen) -> dict:
        """Rank all eligible junctions. Weights are partial overrides or use a full reciprocal comparison matrix."""
        return service().screen(request)

    @api.post("/sites/layer")
    def layer(query: MapQuery) -> dict:
        """Coverage on tract land support, existing service levels, incremental reach and nearby features."""
        return service().layer(query.business, query.ids, query.minutes, query.include_existing)

    @contextmanager
    def solver():
        if not slot.acquire(timeout=0.4):
            raise HTTPException(
                429, "Location solver busy. Retry shortly.", headers={"Retry-After": "2"}
            )
        try:
            yield service()
        finally:
            slot.release()

    @api.post("/sites/allocate")
    def allocate(request: Allocation) -> dict:
        """Exact small-p maximal coverage or population-weighted p-median, with a same-size ranking comparison."""
        with solver() as sites:
            return sites.allocate(request)

    @api.post("/simulation/facilities", tags=["Simulation"])
    def facilities(request: Expansion) -> Study:
        """Compare simulated coverage, borough gains and travel delays on identical support."""
        with solver() as sites:
            return compare(sites, request)

    return api
