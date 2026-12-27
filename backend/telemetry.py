"""Opt-in OTLP with an explicit attribute allowlist. Never export raw request data."""

import os
from typing import Any


class Telemetry:
    def __init__(self, endpoint: str | None = None):
        self.provider: Any = None
        self.tracer: Any = None
        if endpoint:
            from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
            from opentelemetry.sdk.resources import Resource
            from opentelemetry.sdk.trace import TracerProvider
            from opentelemetry.sdk.trace.export import BatchSpanProcessor

            service = os.environ.get("OTEL_SERVICE_NAME", "geomind-api")
            self.provider = TracerProvider(
                resource=Resource({"service.name": service}),
                shutdown_on_exit=False,
            )
            self.provider.add_span_processor(
                BatchSpanProcessor(
                    OTLPSpanExporter(endpoint=endpoint, timeout=3),
                    max_queue_size=512,
                    max_export_batch_size=64,
                    schedule_delay_millis=1500,
                )
            )
            self.tracer = self.provider.get_tracer("geomind.http")

    def begin(self, parent: str, request_id: str) -> Any:
        if self.tracer is None:
            return None
        from opentelemetry.trace import SpanKind
        from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator

        # Only accept a bounded W3C parent. Exclude baggage and vendor trace state.
        context = TraceContextTextMapPropagator().extract({"traceparent": parent[:512]})
        return self.tracer.start_span(
            "HTTP",
            context=context,
            kind=SpanKind.SERVER,
            attributes={"geomind.request_id": request_id},
        )

    def end(self, span: Any, method: str, route: str, status: int) -> str | None:
        if span is None:
            return None
        from opentelemetry.trace import StatusCode

        trace_id = f"{span.get_span_context().trace_id:032x}"
        span.update_name(method + " " + route)
        span.set_attribute("http.request.method", method)
        span.set_attribute("http.route", route)
        span.set_attribute("http.response.status_code", status)
        if status >= 500:
            span.set_status(StatusCode.ERROR)
        span.end()
        return trace_id

    def close(self) -> None:
        if self.provider is not None:
            self.provider.shutdown()
