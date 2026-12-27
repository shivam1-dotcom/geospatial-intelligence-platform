"""Operator endpoints. Request payloads are omitted from the status index."""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Path, Query, Response
from fastapi import Request as HTTPRequest

from .queue import Conflict, Summary
from .service import Request, Runner

Key = Annotated[str, Path(pattern="^[0-9a-f]{64}$")]


@contextmanager
def errors() -> Iterator[None]:
    try:
        yield
    except KeyError as exc:
        raise HTTPException(404, "Unknown job") from exc
    except Conflict as exc:
        raise HTTPException(409, str(exc)) from exc
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            503, "Job queue or artifact service unavailable", headers={"Retry-After": "5"}
        ) from exc


def routes(runner: Runner) -> APIRouter:
    api = APIRouter(tags=["Jobs"])

    @api.get("/pipelines")
    def pipelines(request: HTTPRequest) -> dict:
        """Discover supported background computations without exposing paths or credentials."""
        cfg = runner.options
        data = runner.data
        if cfg.job_mode == "disabled":
            return dict(
                can_manage=False,
                forecast=None,
                dataset=data.meta["dataset"],
                snapshot=runner.snapshot_id,
                mode=cfg.job_mode,
                queue=None,
                storage=None,
                tasks=[],
            )
        try:
            contract = runner.forecast_contract()
        except (OSError, KeyError, ImportError, ValueError):
            contract = None
        return dict(
            can_manage=request.state.role == "operator",
            forecast=contract,
            dataset=data.meta["dataset"],
            snapshot=runner.snapshot_id,
            mode=cfg.job_mode,
            queue="redis" if cfg.redis_url else "sqlite",
            storage="s3" if cfg.s3_bucket else "local",
            tasks=[
                {
                    "kind": "forecast",
                    "description": "Native batch predictions for up to 96 held-out issues",
                },
                {
                    "kind": "simulation",
                    "description": "Five simulated dispatch policies with shared requests",
                },
                {
                    "kind": "report",
                    "description": "Reproducible JSON report with optional simulation",
                },
            ],
        )

    if runner.options.job_mode == "disabled":
        return api

    @api.post("/jobs", status_code=202, response_model=Summary)
    def submit(body: Request, response: Response) -> Summary:
        """Submit a validated, idempotent analysis. Reuse the same ID for identical inputs."""
        with errors():
            result = runner.submit(body).summary()
        response.headers["Location"] = f"/api/v1/jobs/{result.id}"
        return result

    @api.get("/jobs", response_model=list[Summary])
    def list_jobs(
        offset: int = Query(0, ge=0, le=100000), limit: int = Query(20, ge=1, le=100)
    ) -> list[Summary]:
        with errors():
            return [j.summary() for j in runner.queue.store.recent(offset, limit)]

    @api.get("/jobs/{key}", response_model=Summary)
    def details(key: Key) -> Summary:
        with errors():
            return runner.queue.get(key).summary()

    @api.post("/jobs/{key}/{action}", response_model=Summary)
    def control(key: Key, action: Literal["retry", "cancel"]) -> Summary:
        """Cancel publication or explicitly retry a cancelled or failed job."""
        with errors():
            record = runner.queue.control(key, action)
            if action == "retry":
                runner.notify()
            return record.summary()

    @api.get(
        "/jobs/{key}/result",
        response_class=Response,
        responses={200: {"content": {"application/json": {}}}},
    )
    def result(key: Key) -> Response:
        with errors():
            record = runner.queue.get(key)
            if record.status != "succeeded" or not record.result:
                raise HTTPException(409, "Job has no completed result")
            try:
                content = runner.results.get(record.result)
            except (ValueError, OSError) as exc:
                raise HTTPException(
                    503, "Result missing or damaged. Restore the verified artifact."
                ) from exc
            return Response(
                content,
                media_type="application/json",
                headers={
                    "Content-Disposition": f'attachment; filename="geomind-{record.kind}-{key[:16]}.json"',
                    "ETag": f'"{record.result.sha256}"',
                    "Cache-Control": "private, no-store",
                },
            )

    return api
