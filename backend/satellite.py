"""Serve audited map files and nearest-cell inspection without training dependencies."""

from functools import lru_cache
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request, Response

from geomind.satellite.atlas import IMAGES, Atlas


def routes(root: Path) -> APIRouter:
    api = APIRouter(prefix="/satellite", tags=["Earth observation"])

    @lru_cache(maxsize=1)
    def study() -> Atlas:
        try:
            return Atlas(root)
        except (KeyError, FileNotFoundError, ValueError) as exc:
            raise HTTPException(
                503, "Rebuild the local image archive with geomind satellite publish."
            ) from exc

    @api.get("/context")
    def context() -> dict:
        """Date support, composite provenance, class maps, evaluation and available resources."""
        return study().context if (root / "manifest.json").is_file() else {"available": False}

    @api.get(
        "/layer/{name}",
        response_class=Response,
        responses={200: {"content": {"image/png": {}, "image/webp": {}}}},
    )
    def image(name: str, request: Request) -> Response:
        """Fetch one aligned display image by its exact published name."""
        if name not in IMAGES:
            raise HTTPException(404, "Unknown image")
        meta = study().meta
        etag = '"' + meta["files"][name] + '"'
        headers = {
            "ETag": etag,
            "Cache-Control": "private, max-age=0, must-revalidate",
            "Vary": "Authorization",
        }
        if request.headers.get("if-none-match") == etag:
            return Response(status_code=304, headers=headers)
        return Response(
            (root / name).read_bytes(),
            media_type="image/" + name.rsplit(".", 1)[1],
            headers=headers,
        )

    @api.get("/inspect")
    def sample(
        lon: Annotated[float, Query(ge=-180, le=180)], lat: Annotated[float, Query(ge=-85, le=85)]
    ) -> dict:
        """Return the nearest display cell on the common Web Mercator grid with values and classes."""
        return study().inspect(lon, lat)

    return api
