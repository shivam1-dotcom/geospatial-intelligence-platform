import json
import logging
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from backend.api import create_app
from backend.core import Access

OP = "example-key-123456789101112"
AUTH = {"Authorization": "Bearer " + OP}


def test_logs_headers_and_failure_correlation(monkeypatch, caplog):
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", raising=False)
    caplog.set_level(logging.INFO, logger="geomind.http")
    app = create_app(access=Access(operator_key=SecretStr(OP), requests_minute=1))
    with TestClient(app) as client:
        spec = client.get("/openapi.json").json()
        assert spec["security"] == [{"GeoMindKey": []}]
        assert spec["paths"]["/api/v1/health"]["get"]["security"] == []
        assert spec["components"]["securitySchemes"]["GeoMindKey"]["scheme"] == "bearer"
        a = client.get("/api/v1/jobs", headers={"Authorization": "Bearer invalid-secret"})
        b = client.get("/api/v1/jobs/" + "1" * 64, headers=AUTH)
        c = client.get("/api/v1/zones?q=private-query", headers=AUTH)
        assert [a.status_code, b.status_code, c.status_code] == [401, 404, 429]
        assert a.headers["x-request-id"] == a.json()["request_id"]
        assert c.headers["x-request-id"] == c.json()["request_id"]
        entries = [r.message for r in caplog.records if r.name == "geomind.http"]
        assert len(entries) == 3
        logs = [json.loads(r) for r in entries]
        assert [x["request_id"] for x in logs] == [r.headers["x-request-id"] for r in (a, b, c)]
        assert logs[1]["route"] == "/api/v1/jobs/{key}"
        assert len({x["request_id"] for x in logs}) == 3
        assert all(entry["trace_id"] is None for entry in logs)
        for private in (OP, "invalid-secret", "private-query", "1" * 64):
            assert private not in "".join(entries)


@pytest.mark.optional
def test_otlp_http_export_has_allowlisted_attributes_only(monkeypatch):
    pytest.importorskip("opentelemetry.exporter.otlp.proto.http.trace_exporter")
    from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest

    packets = []

    class Receiver(BaseHTTPRequestHandler):
        def do_POST(self):
            assert self.path == "/v1/traces"
            packets.append(self.rfile.read(int(self.headers["Content-Length"])))
            self.send_response(200)
            self.send_header("Content-Type", "application/x-protobuf")
            self.end_headers()

    with HTTPServer(("127.0.0.1", 0), Receiver) as sink:
        listener = threading.Thread(target=sink.serve_forever, daemon=True)
        listener.start()
        monkeypatch.setenv(
            "OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", f"http://127.0.0.1:{sink.server_port}/v1/traces"
        )
        trace = "ab" * 16
        parent = "cd" * 8
        headers = AUTH | {
            "traceparent": f"00-{trace}-{parent}-01",
            "baggage": "id=private-baggage",
            "tracestate": "test=private-state",
        }
        try:
            with TestClient(create_app(access=Access(operator_key=SecretStr(OP)))) as client:
                a = client.get(
                    "/api/v1/spatial/nearest?lon=-73.98498765&lat=40.758", headers=headers
                )
                assert a.status_code == 200 and a.headers["x-trace-id"] == trace
                b = client.post(
                    "/api/v1/copilot/chat", json={"sensitive": "private-body"}, headers=AUTH
                )
                assert b.status_code == 422 and b.headers["x-trace-id"] != trace
        finally:
            sink.shutdown()
            listener.join(timeout=5)

    spans = [
        span
        for packet in packets
        for resource in ExportTraceServiceRequest.FromString(packet).resource_spans
        for scope in resource.scope_spans
        for span in scope.spans
    ]
    assert len(spans) == 2
    span = next(s for s in spans if s.name == "GET /api/v1/spatial/nearest")
    assert span.parent_span_id.hex() == parent and span.trace_id.hex() == trace
    for s in spans:
        assert {a.key for a in s.attributes} == {
            "geomind.request_id",
            "http.request.method",
            "http.route",
            "http.response.status_code",
        }
        assert not s.events
    for secret in (OP, "private-body", "private-state", "private-baggage", "73.98498765"):
        assert secret.encode() not in b"".join(packets)


def test_dedicated_collector_token_cannot_authorize_api_or_socket():
    token = "example-observer-token-11111"
    metrics = {"Authorization": "Bearer " + token}
    with pytest.raises(ValueError, match="viewer or operator"):
        Access(metrics_key=SecretStr(token), require_auth=True)
    with pytest.raises(ValueError, match="distinct"):
        Access(metrics_key=SecretStr(OP), operator_key=SecretStr(OP))
    access = Access(metrics_key=SecretStr(token), operator_key=SecretStr(OP))
    assert access.role_for(token) is None
    with TestClient(create_app(access=access)) as client:
        assert client.get("/metrics").status_code == 401
        assert client.get("/metrics", headers=metrics).status_code == 200
        assert client.get("/metrics", headers=AUTH).status_code == 200
        assert client.get("/api/v1/jobs", headers=metrics).status_code == 401
        assert client.post("/api/v1/jobs", headers=metrics, json={}).status_code == 401
    with TestClient(create_app(access=Access(metrics_key=SecretStr(token)))) as client:
        assert client.get("/metrics").status_code == 401
        assert client.get("/metrics", headers=metrics).status_code == 200
        assert client.get("/api/v1/zones").status_code == 200
