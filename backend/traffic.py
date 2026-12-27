"""Endpoints for the independent road measurements and conditional delay exercise."""

from functools import lru_cache
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query

from geomind.traffic.replay import Replay


def routes(path: Path) -> APIRouter:
    api = APIRouter(prefix="/traffic", tags=["Traffic"])

    @lru_cache(maxsize=1)
    def service() -> Replay:
        try:
            return Replay(path)
        except (FileNotFoundError, ValueError) as exc:
            raise HTTPException(
                503, "Traffic archive missing or incompatible. Run geomind publish-traffic."
            ) from exc

    @api.get("/context")
    def context() -> dict:
        """Study metadata, availability, sensor geometry and period comparisons."""
        if not (path / "manifest.json").is_file():
            return {"available": False}
        s = service()
        return {"available": True, **s.meta, "sensors": s.links}

    @api.get("/recorders")
    def recorders() -> dict:
        """Independent sampled volumes by request, segment, direction and recorder location."""
        s = service()
        return {
            "id": s.meta["id"],
            "sites": s.sites,
            "credit": s.meta["credit"],
            "summary": s.meta["recorders"],
        }

    @api.get("/snapshot")
    def snapshot(
        t: int = Query(ge=0),
        model: str | None = Query(None, max_length=32),
        link: int | None = Query(None, ge=1),
    ) -> dict:
        """One interval with paired errors, calibrated bounds and optional trailing sensor history."""
        return service().snapshot(t, model, link)

    @api.get("/shock")
    def shock(
        t: int = Query(ge=0),
        link: int = Query(ge=1),
        delay: float = Query(0.5, ge=0, le=3),
        steps: int = Query(4, ge=1, le=8),
    ) -> dict:
        """Propagate a one-time relative travel-time increment across endpoint neighbours."""
        return service().shock(t, link, delay, steps)

    return api
