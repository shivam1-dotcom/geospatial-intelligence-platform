"""Read service and static application. Start with geomind serve."""

import csv
import io
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pydantic import BaseModel, ConfigDict, Field
from shapely.geometry import Point, box
from shapely.strtree import STRtree

from backend.cache import FrameCache, Key
from backend.core import API_PREFIX, Access, install
from backend.reference.server import register as register_reference
from backend.snapshot import Snapshot
from geomind.geospatial.operations import distance_m

ROOT = Path(__file__).resolve().parents[1]
Horizon = Literal[15, 30, 60]
Ids = Annotated[list[int] | None, Query(max_length=300)]


class Frame(BaseModel):
    model_config = ConfigDict(extra="allow")
    index: int
    issue: str
    end: str
    horizon: int
    actual: list[float | None]
    previous: list[float | None]
    arrivals: list[float | None]
    model: str | None
    forecast: list[float | None] | None
    lower: list[float | None] | None
    upper: list[float | None] | None


class SpatialFilter(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ring: list[tuple[float, float]] = Field(min_length=3, max_length=512)


def create_app(
    bundle: Path | None = None, access: Access | None = None, *, static: Path | None = None
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.jobs.resume()
        try:
            yield
        finally:
            app.state.jobs.stop()
            app.state.telemetry.close()

    app = FastAPI(
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        title="GeoMind AI",
        description="New York historical mobility. Recorded trips, forecasts and simulated scenarios.",
        version="1.0.0",
    )
    access = access or Access()
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://127.0.0.1:3000", "http://localhost:3000"],
        allow_methods=["GET", "POST"],
        allow_headers=["Authorization", "Content-Type"],
    )
    install(app, access)
    register_reference(app)
    data = Snapshot(bundle or Path(os.getenv("GEOMIND_BUNDLE", str(ROOT / "data/sample/nyc"))))
    app.state.data = data

    def serialize_frame(key: Key) -> tuple[bytes, bool]:
        value = Frame.model_validate(data.frame(*key))
        return value.model_dump_json().encode(), value.model is not None

    cache = FrameCache(serialize_frame)
    app.state.frames = cache
    spatial = STRtree(data.geometries)
    api = APIRouter(prefix=API_PREFIX)

    @app.exception_handler(ValueError)
    async def value_error(request: Request, exc: ValueError) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=422)

    @api.get("/health", tags=["Operations"])
    def health() -> dict:
        return {"status": "ok", "dataset": data.meta["dataset"], "zones": len(data.ids)}

    @app.get("/metrics", include_in_schema=False)
    def metrics() -> Response:
        return Response(generate_latest(), headers={"Content-Type": CONTENT_TYPE_LATEST})

    @api.get("/cities", tags=["Geography"])
    def cities() -> list[dict]:
        return [{"id": "nyc", "name": data.meta["city"], "timezone": data.meta["timezone"]}]

    @api.get("/context", tags=["Replay"])
    def context() -> dict:
        return data.meta | {"models": data.forecasts.info}

    @api.get("/datasets", tags=["Operations"])
    def datasets() -> dict:
        return {
            k: data.meta[k]
            for k in (
                "source",
                "source_url",
                "created",
                "dataset",
                "sources",
                "files",
                "missing_cells",
            )
        }

    @api.get("/zones", tags=["Geography"])
    def zones(
        q: str = Query("", max_length=80),
        bbox: str | None = Query(None, max_length=100),
        offset: int = Query(0, ge=0),
        limit: int = Query(300, ge=1, le=300),
    ) -> dict:
        ids = list(range(len(data.ids)))
        if bbox:
            coords = list(map(float, bbox.split(",")))
            if len(coords) != 4 or not (
                -180 <= coords[0] < coords[2] <= 180 and -90 <= coords[1] < coords[3] <= 90
            ):
                raise ValueError("Use west,south,east,north")
            ids = sorted(spatial.query(box(*coords), predicate="intersects"))
        rows = [
            data.zones[i]
            for i in ids
            if q.casefold() in f"{data.zones[i]['name']} {data.zones[i]['borough']}".casefold()
        ]
        return {"total": len(rows), "items": rows[offset : offset + limit]}

    @api.get("/geometries", tags=["Geography"])
    def features(layer: Literal["zones", "base"] = "zones") -> Response:
        path = data.path / (layer + ".geojson.gz")
        if not path.exists():
            raise HTTPException(404, "Build the offline base layer first")
        return Response(
            path.read_bytes(),
            media_type="application/geo+json",
            headers={
                "Content-Encoding": "gzip",
                "Cache-Control": "private, max-age=3600",
                "Vary": "Authorization",
            },
        )

    @api.get("/map/layers", tags=["Geography"])
    def layers() -> list[str]:
        return ["actual", "arrivals", "balance", "hotspots"] + (
            ["forecast", "error", "uncertainty"] if data.forecasts.info else []
        )

    @api.post("/spatial/query", tags=["Geography"])
    def intersect(body: SpatialFilter) -> dict:
        if not all(-180 <= x <= 180 and -90 <= y <= 90 for x, y in body.ring):
            raise ValueError("Expected WGS84 coordinates")
        from shapely.geometry import Polygon

        poly = Polygon(body.ring)
        if not poly.is_valid or poly.is_empty:
            raise ValueError("Draw a valid polygon")
        return {
            "ids": [data.ids[i] for i in sorted(spatial.query(poly, predicate="intersects"))],
            "method": "Intersects full zone geometry"
            if data.precise
            else "Intersects simplified display geometry",
        }

    @api.get("/spatial/nearest", tags=["Geography"])
    def nearby(
        lon: float = Query(ge=-180, le=180),
        lat: float = Query(ge=-90, le=90),
        limit: int = Query(5, ge=1, le=50),
    ) -> dict:
        inside = [
            data.ids[i] for i in sorted(spatial.query(Point(lon, lat), predicate="intersects"))
        ]
        nearest = sorted(
            [
                {
                    "id": r["zone_id"],
                    "name": r["name"],
                    "metres": round(distance_m((lon, lat), (x, y))),
                }
                for r, (x, y) in zip(data.zones, data.anchors, strict=True)
            ],
            key=lambda r: r["metres"],
        )
        return {"contains": inside, "nearest_anchors": nearest[:limit]}

    @api.get("/mobility/statistics", response_model=Frame, tags=["Replay"])
    def frame(
        request: Request,
        index: int = Query(ge=0),
        horizon: int = Query(60),
        model: str | None = Query(None, max_length=40),
    ) -> Response:
        return cache.response(request, (index, horizon, model))

    @api.get("/mobility/trend", tags=["Replay"])
    def trend(
        index: int = Query(ge=0),
        horizon: int = Query(60),
        ids: Ids = None,
        model: str | None = None,
    ) -> dict:
        return data.trend(index, horizon, ids, model)

    @api.get("/models", tags=["Forecast"])
    @api.get("/experiments", tags=["Forecast"])
    def models() -> dict:
        return data.forecasts.info or {"horizons": {}}

    @api.get("/forecast/demand", response_model=Frame, tags=["Forecast"])
    @api.get("/forecast/uncertainty", response_model=Frame, tags=["Forecast"])
    def forecast(
        request: Request,
        index: int = Query(ge=0),
        horizon: int = 60,
        model: str | None = Query(None, max_length=40),
    ) -> Response:
        return cache.response(request, (index, horizon, model), require_forecast=True)

    @api.get(
        "/mobility/flows",
        tags=["Mobility"],
        description="Compact archive of at most 16 strongest destinations per origin. Use /mobility/patterns and /mobility/od.csv for complete counts.",
    )
    def flows(origin: int | None = None, limit: int = Query(50, ge=1, le=500)) -> list[dict]:
        if origin is not None:
            data.keys([origin])
        return sorted(
            [f for f in data.flows if origin is None or f["origin"] == origin],
            key=lambda f: -f["trips"],
        )[:limit]

    @api.get("/mobility/hotspots", tags=["Mobility"])
    def hotspots(alpha: float = Query(0.05, gt=0, le=1)) -> dict:
        return {
            "method": "Full-period log1p pickups, five nearest anchors, Gi* and BH adjusted q",
            "items": [r for r in data.zones if r["gi_q"] <= alpha and (r["gi_z"] or 0) > 0],
        }

    @api.get("/reports/zones.csv", tags=["Reports"])
    def export(
        index: int, horizon: int = 60, ids: Ids = None, model: str | None = None
    ) -> Response:
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow(
            [
                "dataset",
                "issue",
                "horizon_min",
                "zone_id",
                "name",
                "borough",
                "recorded_pickups",
                "arrivals",
                "model",
                "forecast",
                "lower",
                "upper",
            ]
        )
        result = data.frame(index, horizon, model)
        for k in data.keys(ids):
            row = data.zones[k]
            writer.writerow(
                [
                    data.meta["dataset"],
                    result["issue"],
                    horizon,
                    row["zone_id"],
                    row["name"],
                    row["borough"],
                    result["actual"][k],
                    result["arrivals"][k],
                    result["model"],
                    *[
                        result[key][k] if result[key] is not None else None
                        for key in ("forecast", "lower", "upper")
                    ],
                ]
            )
        return Response(
            out.getvalue(),
            media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="geomind-zones.csv"'},
        )

    from backend.anomalies import routes as anomaly_routes
    from backend.catalog import routes as catalog_routes
    from backend.civic import routes as civic_routes
    from backend.copilot.api import routes as copilot_routes
    from backend.copilot.engine import Copilot
    from backend.environment import routes as environment_routes
    from backend.explain import Explainer
    from backend.explain import routes as explanation_routes
    from backend.explorer import routes as explorer_routes
    from backend.hardware import routes as hardware_routes
    from backend.jobs.api import routes as job_routes
    from backend.jobs.service import JobSettings, Runner
    from backend.lifecycle import routes as lifecycle_routes
    from backend.patterns import routes as pattern_routes
    from backend.planning import routes as planning_routes
    from backend.replay import routes as replay_routes
    from backend.reports import routes as report_routes
    from backend.satellite import routes as satellite_routes
    from backend.services import routes as service_routes
    from backend.sites import routes as site_routes
    from backend.streets import routes as street_routes
    from backend.traffic import routes as traffic_routes
    from geomind.streaming.archive import Archive

    api.include_router(planning_routes(data))
    api.include_router(pattern_routes(data))
    api.include_router(service_routes(data))
    api.include_router(catalog_routes(data))
    api.include_router(hardware_routes(ROOT / "reports"))
    explainer = Explainer(data)
    copilot = Copilot.configured(data, explainer)
    app.state.copilot = copilot
    api.include_router(copilot_routes(copilot))
    api.include_router(explanation_routes(explainer))
    deployment = Path(os.getenv("GEOMIND_DEPLOYMENT_DIR", str(ROOT / "models/operations")))
    api.include_router(lifecycle_routes(deployment, explainer))
    app.state.jobs = Runner(JobSettings(), explainer, deployment)
    api.include_router(job_routes(app.state.jobs))
    api.include_router(report_routes(data))
    traffic = Path(os.getenv("GEOMIND_TRAFFIC", str(ROOT / "data/sample/traffic")))
    streets = Path(os.getenv("GEOMIND_STREETS", str(ROOT / "data/sample/osm-nyc")))
    census = Path(os.getenv("GEOMIND_CENSUS", str(ROOT / "data/sample/census")))
    api.include_router(street_routes(streets, traffic, shared=copilot.svc.streets))
    api.include_router(explorer_routes(data, streets))
    api.include_router(civic_routes(data))
    environment = Path(os.getenv("GEOMIND_ENVIRONMENT", str(ROOT / "data/sample/environment")))
    anomalies = Path(os.getenv("GEOMIND_ANOMALIES", str(ROOT / "data/sample/anomalies")))
    api.include_router(
        replay_routes(
            lambda: Archive(
                data,
                traffic=traffic,
                environment=environment,
                anomalies=anomalies,
                streets=copilot.svc.streets,
            ),
            access,
        )
    )
    api.include_router(
        anomaly_routes(
            anomalies,
            data,
            traffic,
            environment,
            loader=copilot.svc.review_layers,
        )
    )
    api.include_router(
        environment_routes(
            environment,
            census,
            Path(os.getenv("GEOMIND_PARKS", str(streets / "parks"))),
        )
    )
    api.include_router(traffic_routes(traffic))
    api.include_router(
        satellite_routes(Path(os.getenv("GEOMIND_IMAGERY", str(ROOT / "data/sample/imagery"))))
    )
    api.include_router(
        site_routes(
            Path(os.getenv("GEOMIND_SITES", str(ROOT / "data/sample/osm-nyc/sites"))),
            census,
            load=lambda: copilot.svc.sites,
        )
    )
    app.include_router(api)
    web = static or ROOT / "frontend" / "out"
    if (web / "index.html").is_file():
        app.mount("/", StaticFiles(directory=web, html=True), name="dashboard")
    return app
