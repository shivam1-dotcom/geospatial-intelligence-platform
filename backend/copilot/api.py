"""Public contract for stateless chat and deterministic portable reports."""

from threading import BoundedSemaphore

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import HTMLResponse

from backend.copilot.engine import Copilot, Restricted
from backend.copilot.report import render
from geomind.copilot.contracts import Chat, Result


class Reply(Result):
    report_html: str | None = None


def routes(engine: Copilot) -> APIRouter:
    api = APIRouter(prefix="/copilot", tags=["GeoMind Copilot"])
    slot = BoundedSemaphore(1)

    @api.get("/context")
    def context(request: Request) -> dict:
        """Available analytical tools, inference mode, storage and suggested questions."""
        operator = request.state.role == "operator"
        return engine.public(operator=operator) | {"operator": operator}

    def run(request: Request, body: Chat, include_report: bool) -> Reply:
        if not slot.acquire(timeout=1.5):
            raise HTTPException(
                429, "Another analysis is running. Retry shortly.", headers={"Retry-After": "2"}
            )
        try:
            result = engine.answer(body, operator=request.state.role == "operator")
            report = (
                render(result, engine.svc.data)
                if result.status == "answered" and include_report
                else None
            )
            return Reply(**result.model_dump(), report_html=report)
        except Restricted as exc:
            raise HTTPException(403, "Operator access required for this action.") from exc
        except (ValueError, TypeError, KeyError, RuntimeError, OSError) as exc:
            raise HTTPException(503, "The study could not produce a verified response.") from exc
        finally:
            slot.release()

    @api.post("/chat", response_model=Reply)
    def chat(
        body: Chat, request: Request, response: Response, include_report: bool = False
    ) -> Reply:
        """Run an English analytical question. Return previous context on the next turn to follow up.

        Browser clients may request a standalone HTML download in the same response.
        Clarifications and unsupported questions have no numeric result.
        """
        response.headers["Cache-Control"] = "no-store"
        return run(request, body, include_report)

    @api.post("/report", response_class=HTMLResponse)
    def report(body: Chat, request: Request) -> HTMLResponse:
        """Execute a question once and return a self-contained printable HTML attachment."""
        result = run(request, body, True)
        if not result.report_html:
            status = 503 if result.status == "unavailable" else 422
            raise HTTPException(status, result.message)
        return HTMLResponse(
            result.report_html,
            headers={
                "Cache-Control": "no-store",
                "Content-Disposition": f'attachment; filename="geomind-{result.id}.html"',
            },
        )

    return api
