"""HTTP service configuration, role checks, request limits and observability."""

import hmac
import json
import logging
import os
import time
from collections import defaultdict, deque
from uuid import uuid4

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from prometheus_client import Counter, Histogram
from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from backend.reference.guide import annotate
from backend.telemetry import Telemetry

logger = logging.getLogger("geomind.http")
API_PREFIX = "/api/v1"
REQUESTS = Counter("geomind_http_requests", "HTTP requests", ["path", "code"])
LATENCY = Histogram("geomind_request_duration_seconds", "Handler duration", ["path"])


class Access(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="GEOMIND_", env_file=".env", extra="ignore", hide_input_in_errors=True
    )
    viewer_key: SecretStr | None = None
    operator_key: SecretStr | None = None
    metrics_key: SecretStr | None = None
    requests_minute: int = Field(default=360, ge=1, le=100000)
    require_auth: bool = False

    @model_validator(mode="after")
    def check_keys(self) -> "Access":
        keys = [k.get_secret_value() for k in (self.viewer_key, self.operator_key) if k]
        if self.require_auth and not keys:
            raise ValueError("Configure a viewer or operator key when requiring auth")
        if self.metrics_key:
            keys.append(self.metrics_key.get_secret_value())
        if any(len(key) < 20 for key in keys) or len(set(keys)) != len(keys):
            raise ValueError("Use distinct high-entropy keys (at least 20 characters)")
        return self

    def role(self, request: Request) -> str | None:
        auth = request.headers.get("authorization", "")
        token = auth[7:] if auth[:7].lower() == "bearer " else ""
        if request.scope["path"] == "/metrics" and self.metrics_key:
            if hmac.compare_digest(token.encode(), self.metrics_key.get_secret_value().encode()):
                return "metrics"
            if not (self.operator_key or self.viewer_key):
                return None
        return self.role_for(token)

    def role_for(self, token: str) -> str | None:
        if not self.require_auth and not self.viewer_key and not self.operator_key:
            return "operator"
        for role, key in (("operator", self.operator_key), ("viewer", self.viewer_key)):
            if key and hmac.compare_digest(token.encode(), key.get_secret_value().encode()):
                return role
        return None


def _document(app: FastAPI, access: Access) -> None:
    original = app.openapi

    def schema() -> dict:
        result = original()
        result.setdefault("components", {}).setdefault("securitySchemes", {})["GeoMindKey"] = {
            "type": "http",
            "scheme": "bearer",
            "description": "Session key for a viewer or operator. The unconfigured local demo has operator access.",
        }
        secured: list[dict[str, list[str]]] = [{"GeoMindKey": []}]
        if not access.require_auth and not access.viewer_key and not access.operator_key:
            secured.append({})
        result["security"] = secured
        result["paths"]["/api/v1/health"]["get"]["security"] = []
        annotate(result, requires_operator)
        return result

    app.openapi = schema  # type: ignore[method-assign]


VIEWER_ACTIONS = frozenset(
    {
        "/api/v1/spatial/query",
        "/api/v1/environment/study",
        "/api/v1/forecast/batch",
        "/api/v1/reports/generate",
        "/api/v1/copilot/chat",
        "/api/v1/copilot/report",
    }
)


def requires_operator(path: str, method: str) -> bool:
    return (
        path == "/metrics"
        or path.startswith("/api/v1/jobs")
        or (method != "GET" and path not in VIEWER_ACTIONS)
    )


def install(app: FastAPI, access: Access) -> None:
    clients: dict[str, deque[float]] = defaultdict(deque)
    telemetry = Telemetry(os.getenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT"))
    app.state.telemetry = telemetry
    _document(app, access)

    def authorize(request: Request, path: str, start: float, trace: str) -> Response | None:
        if path == "/api/v1/health" or request.method == "OPTIONS":
            return None
        role = access.role(request)
        if role is None:
            return JSONResponse(
                {"detail": "Sign in with a GeoMind access key", "request_id": trace},
                401,
                headers={"WWW-Authenticate": "Bearer"},
            )
        if role == "viewer" and requires_operator(path, request.method):
            return JSONResponse({"detail": "Operator access required", "request_id": trace}, 403)
        request.state.role = role
        ip = request.client.host if request.client else "local"
        if len(clients) >= 4096 and ip not in clients:
            for old in list(clients):
                if clients[old] and clients[old][-1] <= start - 60:
                    del clients[old]
            if len(clients) >= 4096:
                ip = "overflow"
        history = clients[ip]
        while history and history[0] <= start - 60:
            history.popleft()
        if len(history) >= access.requests_minute:
            return JSONResponse(
                {"detail": "Rate limit reached", "request_id": trace},
                429,
                headers={"Retry-After": "60"},
            )
        history.append(start)
        return None

    @app.middleware("http")
    async def guard(request: Request, call_next):
        start = time.perf_counter()
        trace = uuid4().hex
        path = request.scope["path"]
        protected = path.startswith("/api/") or path == "/metrics"
        span = telemetry.begin(request.headers.get("traceparent", ""), trace) if protected else None
        method = (
            request.method
            if request.method in {"GET", "POST", "PUT", "DELETE", "PATCH", "HEAD", "OPTIONS"}
            else "OTHER"
        )
        code = 500
        try:
            response = authorize(request, path, start, trace) if protected else None
            if response is None:
                response = await call_next(request)
            code = response.status_code
        finally:
            route = getattr(
                request.scope.get("route"), "path", "unrouted" if protected else "static"
            )
            # A child router can retain its relative route template. Only use
            # constants and templates here, never insert a client path parameter.
            if (
                path.startswith(API_PREFIX + "/")
                and route.startswith("/")
                and not route.startswith(API_PREFIX + "/")
            ):
                route = API_PREFIX + route
            elapsed = time.perf_counter() - start
            LATENCY.labels(route).observe(elapsed)
            REQUESTS.labels(route, str(code)).inc()
            trace_id = telemetry.end(span, method, route, code)
            if protected:
                logger.info(
                    json.dumps(
                        {
                            "request_id": trace,
                            "trace_id": trace_id,
                            "method": method,
                            "route": route,
                            "code": code,
                            "ms": round(elapsed * 1000, 2),
                        }
                    )
                )
        response.headers["X-Request-ID"] = trace
        if trace_id:
            response.headers["X-Trace-ID"] = trace_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        return response
