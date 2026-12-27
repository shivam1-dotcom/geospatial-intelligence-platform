"""Typed analytical tasks, bounded retries and cancellable publication."""

import json
import logging
import threading
from functools import cached_property
from pathlib import Path
from typing import Annotated, Literal

from prometheus_client import Counter, Gauge, Histogram
from pydantic import BaseModel, ConfigDict, Field, RootModel, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from backend.explain import Explainer
from backend.planning import evaluate
from backend.reports import Analysis, build
from geomind.fleet.contracts import Scenario
from geomind.io import fingerprint

from .artifacts import Artifacts
from .queue import Conflict, Job, Queue, RedisStore, SQLiteStore, Store

LOG = logging.getLogger("geomind.work")
COUNT = Counter("geomind_jobs", "Background job outcomes", ["kind", "outcome"])
DURATION = Histogram("geomind_job_duration_seconds", "Analytical worker duration", ["kind"])
POLL = Gauge("geomind_worker_last_poll_seconds", "Unix time of last successful worker cycle")
LEASE = Gauge("geomind_worker_lease_seconds", "Duration of an analytical job lease")


class JobSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="GEOMIND_", env_file=".env", extra="ignore")
    job_dir: Path = Path("runs/jobs")
    job_mode: Literal["local", "external", "disabled"] = "local"
    job_namespace: str = Field(default="nyc", pattern=r"^[a-zA-Z0-9_-]{1,64}$")
    redis_url: SecretStr | None = None
    s3_bucket: str | None = None
    s3_endpoint: str | None = None
    lease_seconds: int = Field(default=180, ge=10, le=3600)

    @model_validator(mode="after")
    def storage(self) -> "JobSettings":
        if self.s3_endpoint and not self.s3_bucket:
            raise ValueError("Set a private result bucket for the S3 endpoint")
        return self


class Task(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Forecast(Task):
    kind: Literal["forecast"]
    issues: list[Annotated[int, Field(strict=True, ge=0)]] = Field(min_length=1, max_length=96)
    zone_ids: list[Annotated[int, Field(strict=True, ge=1, le=263)]] | None = Field(
        None, min_length=1, max_length=263
    )


class Report(Task):
    kind: Literal["report"]
    analysis: Analysis


class Simulation(Task):
    kind: Literal["simulation"]
    scenario: Scenario


Request = Annotated[Forecast | Report | Simulation, Field(discriminator="kind")]


class StoredTask(RootModel[Request]):
    """Validate the stored discriminated payload again in the worker process."""


class Runner:
    def __init__(self, options: JobSettings, explainer: Explainer, deployment: Path):
        self.options = options
        self.data = explainer.data
        self.explainer = explainer
        self.deployment = deployment
        self.done = threading.Event()
        self.wake = threading.Event()
        self.lock = threading.Lock()
        self.thread: threading.Thread | None = None

    @cached_property
    def queue(self) -> Queue:
        cfg = self.options
        if cfg.job_mode == "disabled":
            raise RuntimeError("Queue disabled in this deployment")
        store: Store
        if cfg.redis_url:
            store = RedisStore(cfg.redis_url.get_secret_value(), cfg.job_namespace)
        else:
            store = SQLiteStore(cfg.job_dir / "queue.sqlite")
        return Queue(store, cfg.lease_seconds)

    @cached_property
    def results(self) -> Artifacts:
        o = self.options
        return Artifacts(o.job_dir / "artifacts", o.s3_bucket, o.s3_endpoint)

    @cached_property
    def snapshot_id(self) -> str:
        d = self.data
        book = d.forecasts.info or {}
        return fingerprint(
            [
                d.meta["files"],
                book.get("id"),
                book.get("files"),
                {k: x["sha256"] for k, x in d.forecasts.challengers.items()},
            ]
        )

    def forecast_contract(self) -> dict:
        from geomind.io import read_json
        from geomind.lifecycle.package import location
        from geomind.lifecycle.serving import catalog

        active = catalog(self.deployment)
        card = read_json(location(self.deployment, active["active"]) / "card.json")
        horizon = card["contract"]["horizon"]
        if self.data.meta["dataset"] != card["contract"]["dataset"]:
            raise ValueError("The release and snapshot refer to different datasets")
        return {
            "release": active["active"],
            "generation": active["generation"],
            "horizon": horizon,
            "first": self.data.meta["test_start"],
            "last": len(self.data.pickups) - horizon // 15,
        }

    def submit(self, task: Request) -> Job:
        payload = dict(request=task.model_dump(mode="json"), snapshot=self.snapshot_id)
        d = self.data
        if isinstance(task, Forecast):
            active = self.forecast_contract()
            horizon = active["horizon"]
            if len(set(task.issues)) != len(task.issues):
                raise ValueError("Use distinct issue indices")
            for t in task.issues:
                d.check(t, horizon)
                if t < d.meta["test_start"]:
                    raise ValueError("Use an issue within the holdout window")
            d.keys(task.zone_ids)
            payload.update(release=active["release"], generation=active["generation"])
        elif isinstance(task, Simulation):
            s = task.scenario
            d.check(s.index, s.horizon)
            if not d.forecasts.resolve(s.index, s.horizon, s.model):
                raise ValueError("Simulation requires a published historical forecast")
        else:
            analysis = task.analysis
            d.check(analysis.index, analysis.horizon)
            d.keys(analysis.ids)
            if analysis.simulate and not analysis.scenario:
                raise ValueError("A simulated report requires a scenario")
        job = self.queue.submit(task.kind, d.meta["dataset"], payload)
        if job.status == "queued":
            self.notify()
        return job

    def compute(self, job: Job) -> dict:
        if job.dataset != self.data.meta["dataset"] or job.payload["snapshot"] != self.snapshot_id:
            raise ValueError("Worker dataset differs from submission")
        task = StoredTask.model_validate(job.payload["request"]).root
        if task.kind != job.kind:
            raise ValueError("Job type mismatch")
        if isinstance(task, Forecast):
            from geomind.lifecycle.serving import Predictor, catalog

            active = catalog(self.deployment)
            worker = Predictor(
                self.deployment, self.explainer.design(), active, job.payload["release"]
            )
            result = worker.infer(task.issues, task.zone_ids)
            return result | {"submitted_generation": job.payload["generation"]}
        if isinstance(task, Simulation):
            return evaluate(self.data, task.scenario, simulation=True)
        return build(self.data, task.analysis)

    def once(self) -> bool:
        job = self.queue.claim()
        if not job:
            return False
        kind = job.kind
        status = "superseded"
        with DURATION.labels(kind).time():
            try:
                try:
                    data = self.compute(job)
                    if self.queue.get(job.id).revision != job.revision:
                        return True
                    ref = self.results.put(data)
                except ValueError:
                    status = self.queue.finish(
                        job, None, "Inputs incompatible with this study or its constraints"
                    ).status
                except Exception as exc:
                    LOG.warning(json.dumps({"job": job.id, "exception": type(exc).__name__}))
                    status = self.queue.finish(
                        job, None, "Worker or storage error", transient=True
                    ).status
                else:
                    status = self.queue.finish(job, ref).status
            except Conflict:
                pass
            finally:
                COUNT.labels(kind, status).inc()
                LOG.info(
                    json.dumps(
                        {"job": job.id, "kind": kind, "outcome": status, "attempt": job.attempts}
                    )
                )
        return True

    def serve(self, heartbeat: Path | None = None) -> None:
        LEASE.set(self.options.lease_seconds)
        while not self.done.is_set():
            try:
                self.wake.clear()
                worked = self.once()
                if heartbeat:
                    heartbeat.touch()
                POLL.set_to_current_time()
                if not worked:
                    self.wake.wait(1)
            except Exception as exc:
                LOG.error(json.dumps({"queue": "unavailable", "exception": type(exc).__name__}))
                self.wake.wait(3)

    def notify(self) -> None:
        if self.options.job_mode != "local":
            return
        with self.lock:
            if not self.thread or not self.thread.is_alive():
                self.done.clear()
                self.thread = threading.Thread(target=self.serve, name="geomind-jobs", daemon=True)
                self.thread.start()
            self.wake.set()

    def resume(self) -> None:
        if self.options.job_mode == "disabled":
            return
        if self.options.redis_url or (self.options.job_dir / "queue.sqlite").exists():
            self.notify()

    def stop(self) -> None:
        self.done.set()
        self.wake.set()
        if self.thread:
            self.thread.join(timeout=10)
