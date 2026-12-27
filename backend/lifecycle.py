"""Read-only registry inspection and native, delay-aware historical inference."""

import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Annotated

from fastapi import APIRouter, HTTPException, Query
from prometheus_client import Counter, Histogram
from pydantic import BaseModel, ConfigDict, Field

from backend.explain import Explainer
from geomind.io import read_json

if TYPE_CHECKING:
    from geomind.lifecycle.serving import Predictor

REQUESTS = Counter("geomind_model_predictions", "Native point predictions", ["scope"])
SECONDS = Histogram(
    "geomind_model_inference_seconds",
    "Historical native inference including feature construction",
    ["scope"],
)
Release = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class InferenceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    issues: list[int] = Field(min_length=1, max_length=32)
    zone_ids: list[int] | None = Field(None, min_length=1, max_length=263)
    release: Release | None = None


class IssuedForecast(BaseModel):
    index: int
    issue: str
    end: str
    observed_until_exclusive: str
    forecast: list[float]
    lower: list[float]
    upper: list[float]


class Inference(BaseModel):
    dataset: str
    id: str
    generation: int
    active: bool
    version: int
    horizon: int
    level: float
    historical: bool
    zone_ids: list[int]
    frames: list[IssuedForecast]


class Registry(BaseModel):
    active: str
    generation: int
    versions: list[dict]
    history: list[dict]
    aliases: list[dict]
    monitored: bool
    source: str


class Monitoring(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: str
    generation: int
    dataset: str
    horizon: int
    reference: dict
    settings: dict
    test: dict
    periods: list[dict]
    daily: list[dict]


@contextmanager
def valid_export() -> Iterator[None]:
    try:
        yield
    except (FileNotFoundError, ImportError) as exc:
        raise HTTPException(503, "No installed deployment for this study") from exc
    except (OSError, ValueError, TypeError, IndexError, KeyError) as exc:
        raise HTTPException(503, "Deployment files do not match the active study") from exc


def routes(home: Path, explainer: Explainer) -> APIRouter:
    api = APIRouter(tags=["Model operations"])
    mutex = threading.Lock()
    cached: Predictor | None = None

    def state() -> dict:
        from geomind.lifecycle.serving import catalog

        return catalog(home)

    @api.get("/models/registry", response_model=Registry)
    def registry() -> dict:
        """Deployment history, tracked model parameters and validation gates."""
        from geomind.lifecycle.gates import digest
        from geomind.lifecycle.package import location
        from geomind.lifecycle.serving import monitoring

        with valid_export():
            info = state()
            versions = []
            for receipt in info["versions"]:
                card = read_json(location(home, receipt["id"]) / "card.json")
                if (
                    digest(card) != receipt["id"]
                    or card["contract"]["dataset"] != explainer.data.meta["dataset"]
                ):
                    raise ValueError("Incompatible release")
                versions.append(receipt | {"card": card})
            return info | dict(
                versions=versions,
                monitored=monitoring(home, info) is not None,
                source="journal" if (home / "deployments.sqlite").exists() else "export",
            )

    @api.get("/models/monitoring", response_model=Monitoring)
    def quality() -> dict:
        """Post-selection metrics. Historical labels are separate from the prediction routes."""
        from geomind.lifecycle.serving import monitoring

        with valid_export():
            report = monitoring(home, state())
            if not report or report["dataset"] != explainer.data.meta["dataset"]:
                raise HTTPException(404, "Monitoring has not completed for this deployment")
            return report

    def run(request: InferenceRequest, scope: str) -> dict:
        from geomind.lifecycle.serving import Predictor

        nonlocal cached
        if not mutex.acquire(timeout=8):
            raise HTTPException(
                503, "Native inference busy. Retry the request.", headers={"Retry-After": "2"}
            )
        try:
            with SECONDS.labels(scope).time():
                with valid_export():
                    info = state()
                    key = request.release or info["active"]
                    if key not in {step["active"] for step in info["history"]}:
                        raise HTTPException(
                            404, "Choose a previously activated version of this study"
                        )
                    if not cached or (cached.generation, cached.identifier) != (
                        info["generation"],
                        key,
                    ):
                        cached = Predictor(home, explainer.design(), info, key)
                answer = cached.infer(request.issues, request.zone_ids)
                REQUESTS.labels(scope).inc(len(answer["zone_ids"]) * len(answer["frames"]))
                return answer
        finally:
            mutex.release()

    @api.get("/forecast/online", response_model=Inference)
    def online(
        index: Annotated[int, Query(ge=0)],
        zone_ids: Annotated[list[int] | None, Query(min_length=1, max_length=263)] = None,
        release: Annotated[str | None, Query(pattern=r"^[0-9a-f]{64}$")] = None,
    ) -> dict:
        """Score a historical issue with as-of features and no target values."""
        return run(InferenceRequest(issues=[index], zone_ids=zone_ids, release=release), "online")

    @api.post("/forecast/batch", response_model=Inference)
    def batch(request: InferenceRequest) -> dict:
        """Score up to 32 historical issues on a single pinned model generation."""
        return run(request, "batch")

    return api
