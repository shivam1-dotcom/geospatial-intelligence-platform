"""Expose an audited historical trial without loading a device runtime."""

import json
from functools import lru_cache
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field

from geomind.io import read_json


class Sample(BaseModel):
    total: float = Field(gt=0)
    compute: float = Field(ge=0)
    input: float = Field(ge=0)
    output: float = Field(ge=0)


class Timing(BaseModel):
    median: float
    min: float
    max: float


class Measurement(BaseModel):
    size: int
    release: str
    first_call_ms: Sample
    measurements_ms: list[Sample] = Field(min_length=5, max_length=5)
    times_ms: dict[str, Timing]
    memory_bytes: dict[str, int | None]
    prepare_ms: float
    score_mae: float | None
    stable: bool
    chunk: int | None


class Worker(BaseModel):
    task: str
    engine: str
    device: Literal["cpu", "cuda"]
    wall_seconds: float
    tuning: dict | None
    rows: list[Measurement]


class Comparison(BaseModel):
    base: str
    other: str
    size: int
    task: str
    eligible: bool
    consistency: dict[str, float | bool | int | None]
    median_ratio: float | None = None
    faster: str | None = None


class Device(BaseModel):
    cpu: str
    logical: int
    thread_cap: int
    ram_bytes: int
    os: str
    python: str
    packages: dict[str, str]
    nvml: dict[str, int | str]


class Evidence(BaseModel):
    receipt: str
    spec: str
    warm_calls: int
    measurements: int
    gpu_pairs: int
    pairs: int
    ineligible: list[dict]
    raw_checks: dict


class HardwareStudy(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    tasks: list[str]
    started: str
    finished: str
    hardware: Device
    engines: list[Worker]
    comparisons: list[Comparison]
    audit: Evidence
    bytes: int
    historical: Literal[True] = True


def verified(receipt: bytes, checks: dict) -> HardwareStudy:
    """Recheck the complete table and match it to an independently archived array audit."""
    from pipelines.accelerator_audit import audit_bytes

    actual = audit_bytes(receipt)
    recorded = checks.get("raw_checks")
    if (
        actual != dict(checks, raw_checks=None)
        or not recorded
        or recorded["verified_outputs"] != actual["measurements"]
        or recorded["recomputed_comparisons"] != actual["pairs"]
    ):
        raise ValueError("Unmatched array audit")
    return HardwareStudy.model_validate(
        dict(json.loads(receipt), audit=checks, bytes=len(receipt), historical=True)
    )


def routes(reports: Path) -> APIRouter:
    api = APIRouter(prefix="/experiments/acceleration", tags=["Experiments"])
    trial = reports / "acceleration.json"
    checks = reports / "acceleration-audit.json"

    @lru_cache(maxsize=1)
    def load(stamp: tuple[int, ...]) -> tuple[bytes, HardwareStudy]:
        raw = trial.read_bytes()
        return raw, verified(raw, read_json(checks))

    def evidence() -> tuple[bytes, HardwareStudy]:
        try:
            return load(
                tuple(
                    i
                    for file in (trial, checks)
                    for i in (file.stat().st_mtime_ns, file.stat().st_size)
                )
            )
        except (FileNotFoundError, ImportError) as error:
            raise HTTPException(
                503, "The hardware study is unavailable on this installation"
            ) from error
        except (
            TypeError,
            ValueError,
            KeyError,
            ArithmeticError,
            IndexError,
            AttributeError,
            OSError,
        ) as error:
            raise HTTPException(503, "The hardware study failed verification") from error

    @api.get("", response_model_exclude_none=False)
    def comparison() -> HardwareStudy:
        """Host-to-host timings with five repeats. Excluded comparisons have a null ratio."""
        return evidence()[1]

    @api.get(
        "/receipt", response_class=Response, responses={200: {"content": {"application/json": {}}}}
    )
    def original() -> Response:
        """Download the exact, checksum-verifiable benchmark record."""
        raw, study = evidence()
        return Response(
            raw,
            media_type="application/json",
            headers={
                "Content-Disposition": 'attachment; filename="geomind-acceleration.json"',
                "ETag": f'"{study.audit.receipt}"',
                "Cache-Control": "private, no-cache",
            },
        )

    return api
