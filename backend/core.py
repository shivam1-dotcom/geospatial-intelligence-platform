"""HTTP service configuration, role checks, request limits and observability."""

import hmac
import json
import logging
import time
from collections import defaultdict, deque
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from prometheus_client import Counter, Histogram
from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger("geomind.http")
REQUESTS = Counter("geomind_http_requests", "HTTP requests", ["path", "code"])
LATENCY = Histogram("geomind_request_duration_seconds", "Handler duration", ["path"])


class Access(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="GEOMIND_", env_file=".env", extra="ignore")
    viewer_key: SecretStr | None = None
    operator_key: SecretStr | None = None
    requests_minute: int = Field(default=360, ge=1, le=100000)
    require_auth: bool = False

    @model_validator(mode="after")
    def check_keys(self) -> "Access":
        keys = [k.get_secret_value() for k in (self.viewer_key, self.operator_key) if k]
        if self.require_auth and not keys:
            raise ValueError("Configure a viewer or operator key when requiring auth")
        if any(len(key) < 20 for key in keys) or len(set(keys)) != len(keys):
            raise ValueError("Use distinct high-entropy keys (at least 20 characters)")
        return self

    def role(self, request: Request) -> str | None:
        auth = request.headers.get("authorization", "")
        return self.role_for(auth[7:] if auth[:7].lower() == "bearer " else "")

    def role_for(self, token: str) -> str | None:
        if not self.require_auth and not self.viewer_key and not self.operator_key:
            return "operator"
        for role, key in (("operator", self.operator_key), ("viewer", self.viewer_key)):
            if key and hmac.compare_digest(token.encode(), key.get_secret_value().encode()):
                return role
        return None


def install(app: FastAPI, access: Access) -> None:
    clients: dict[str, deque[float]] = defaultdict(deque)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        start = time.perf_counter()
        trace = uuid4().hex
        path = request.url.path
        protected = path.startswith("/api/") or path == "/metrics"
        if protected and path != "/api/v1/health" and request.method != "OPTIONS":
            role = access.role(request)
            if role is None:
                return JSONResponse(
                    {"detail": "Sign in with a GeoMind access key", "request_id": trace},
                    401,
                    headers={"WWW-Authenticate": "Bearer"},
                )
            if role == "viewer" and (
                (
                    request.method != "GET"
                    and path
                    not in {
                        "/api/v1/spatial/query",
                        "/api/v1/environment/study",
                        "/api/v1/forecast/batch",
                        "/api/v1/reports/generate",
                        "/api/v1/copilot/chat",
                        "/api/v1/copilot/report",
                    }
                )
                or path == "/metrics"
                or path.startswith("/api/v1/jobs")
            ):
                return JSONResponse(
                    {"detail": "Operator access required", "request_id": trace}, 403
                )
            request.state.role = role
            ip = request.client.host if request.client else "local"
            if len(clients) > 4096:
                for old in list(clients):
                    if clients[old] and clients[old][-1] < start - 60:
                        del clients[old]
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
        response = await call_next(request)
        response.headers["X-Request-ID"] = trace
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        route = getattr(request.scope.get("route"), "path", "static")
        elapsed = time.perf_counter() - start
        LATENCY.labels(route).observe(elapsed)
        REQUESTS.labels(route, str(response.status_code)).inc()
        if protected:
            logger.info(
                json.dumps(
                    {
                        "request_id": trace,
                        "method": request.method,
                        "route": route,
                        "code": response.status_code,
                        "ms": round(elapsed * 1000, 2),
                    }
                )
            )
        return response
