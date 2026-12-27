"""Read-only terrain, heat, park, air and precipitation endpoints."""

import gzip
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request, Response

from geomind.environment.contracts import Study
from geomind.environment.service import Environment


def routes(root: Path, census: Path, parks: Path) -> APIRouter:
    api = APIRouter(prefix="/environment", tags=["Historical environment"])

    @lru_cache(maxsize=1)
    def data() -> Environment:
        try:
            return Environment(root, census, parks)
        except (KeyError, OSError, ValueError) as exc:
            raise HTTPException(
                503, "Missing or incompatible environmental data. Run geomind environment publish."
            ) from exc

    @api.get("/context")
    def context() -> dict:
        """Study dates, QA choices, tracts, attribution and source availability."""
        return data().context() if (root / "manifest.json").is_file() else {"available": False}

    @api.post("/study")
    def analyze(spec: Study) -> dict:
        """Return a layer in Census map order. Nulls mean outside the selection or missing support."""
        return data().analyze(spec)

    @api.get("/series")
    def series(
        layer: Literal["air", "rain"],
        station: str = Query(min_length=1, max_length=32),
        day: date = Query(),
        days: int = Query(31, ge=1, le=366),
    ) -> dict:
        """Observation and historical predictions through the end day, clipped to the chosen archive."""
        return data().series(layer, station, day, days)

    @api.get("/episodes")
    def episodes(
        sensor: str = Query(min_length=1, max_length=96), year: int = Query(2024, ge=2023, le=2024)
    ) -> dict:
        """All recorded FloodNet episodes starting in a GMT calendar year at one deployed sensor."""
        return data().episodes(sensor, year)

    @api.get(
        "/parks",
        response_class=Response,
        responses={200: {"content": {"application/geo+json": {}}}},
    )
    def mapped_parks(request: Request) -> Response:
        """Map of OSM park polygons simplified by four metres. Attribution and ODbL apply."""
        d = data()
        body = d.park_layer.read_bytes()
        headers = {
            "ETag": '"' + d.green["id"] + '"',
            "Vary": "Accept-Encoding",
            "Link": '<https://opendatacommons.org/licenses/odbl/1-0/>; rel="license"',
        }
        if "gzip" in {
            s.strip().lower() for s in request.headers.get("Accept-Encoding", "").split(",")
        }:
            headers["Content-Encoding"] = "gzip"
        else:
            body = gzip.decompress(body)
        return Response(body, media_type="application/geo+json", headers=headers)

    return api
