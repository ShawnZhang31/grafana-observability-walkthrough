"""课堂演示用的统一可观测初始化。

代码同时演示两条指标路径：
1. Prometheus Client 暴露 /metrics，由 Prometheus 拉取。
2. OpenTelemetry SDK 通过 OTLP 推送指标、日志和链路。
"""

from __future__ import annotations

import json
import logging
import os
import socket
from datetime import datetime, timezone

from fastapi import FastAPI, Request
from opentelemetry import _logs, metrics, trace
from opentelemetry.exporter.otlp.proto.grpc._log_exporter import OTLPLogExporter
from opentelemetry.exporter.otlp.proto.grpc.metric_exporter import OTLPMetricExporter
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
from opentelemetry.sdk._logs import LoggerProvider, LoggingHandler
from opentelemetry.sdk._logs.export import BatchLogRecordProcessor
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from prometheus_client import Counter, Histogram, make_asgi_app


REQUESTS = Counter(
    "demo_http_requests_total",
    "演示应用收到的 HTTP 请求总数。",
    ["service", "route", "method", "status_code"],
)

LATENCY = Histogram(
    "demo_http_request_duration_seconds",
    "演示应用 HTTP 请求耗时（秒）。",
    ["service", "route", "method"],
    buckets=(0.01, 0.025, 0.05, 0.1, 0.2, 0.3, 0.5, 1.0, 2.0, 5.0),
)


class ChineseJsonFormatter(logging.Formatter):
    """将控制台日志输出为可搜索 JSON，并显式带上 Trace 关联字段。"""

    def __init__(self, service_name: str) -> None:
        super().__init__()
        self.service_name = service_name

    def format(self, record: logging.LogRecord) -> str:
        span_context = trace.get_current_span().get_span_context()
        payload: dict[str, object] = {
            "@timestamp": datetime.now(timezone.utc).isoformat(),
            "severity": record.levelname,
            "service_name": self.service_name,
            "message": record.getMessage(),
        }
        if span_context.is_valid:
            payload["trace_id"] = f"{span_context.trace_id:032x}"
            payload["span_id"] = f"{span_context.span_id:016x}"
        for field in ("sku", "order_id", "chaos_mode"):
            if hasattr(record, field):
                payload[field] = getattr(record, field)
        return json.dumps(payload, ensure_ascii=False)


def configure_telemetry(app: FastAPI, service_name: str):
    """初始化 Trace、Metric、Log 三种信号，并返回 tracer 和 meter。"""

    endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://localhost:4317")
    resource = Resource.create(
        {
            "service.name": service_name,
            "service.instance.id": socket.gethostname(),
            "service.namespace": "可观测课堂",
            "deployment.environment.name": "培训环境",
        }
    )

    tracer_provider = TracerProvider(resource=resource)
    tracer_provider.add_span_processor(
        BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint, insecure=True))
    )
    trace.set_tracer_provider(tracer_provider)

    metric_reader = PeriodicExportingMetricReader(
        OTLPMetricExporter(endpoint=endpoint, insecure=True),
        export_interval_millis=5_000,
    )
    meter_provider = MeterProvider(resource=resource, metric_readers=[metric_reader])
    metrics.set_meter_provider(meter_provider)

    logger_provider = LoggerProvider(resource=resource)
    logger_provider.add_log_record_processor(
        BatchLogRecordProcessor(OTLPLogExporter(endpoint=endpoint, insecure=True))
    )
    _logs.set_logger_provider(logger_provider)

    root_logger = logging.getLogger()
    root_logger.setLevel(logging.INFO)
    root_logger.handlers.clear()
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(ChineseJsonFormatter(service_name))
    root_logger.addHandler(console_handler)
    root_logger.addHandler(LoggingHandler(logger_provider=logger_provider))

    FastAPIInstrumentor.instrument_app(app, tracer_provider=tracer_provider)
    HTTPXClientInstrumentor().instrument(tracer_provider=tracer_provider)

    @app.middleware("http")
    async def prometheus_metrics(request: Request, call_next):
        started = __import__("time").perf_counter()
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
            return response
        finally:
            elapsed = __import__("time").perf_counter() - started
            route_object = request.scope.get("route")
            route = getattr(route_object, "path", request.url.path)
            labels = {
                "service": service_name,
                "route": route,
                "method": request.method,
            }
            REQUESTS.labels(**labels, status_code=str(status_code)).inc()
            span_context = trace.get_current_span().get_span_context()
            exemplar = None
            if span_context.is_valid:
                exemplar = {"trace_id": f"{span_context.trace_id:032x}"}
            LATENCY.labels(**labels).observe(elapsed, exemplar=exemplar)

    app.mount("/metrics", make_asgi_app())
    return trace.get_tracer(service_name), metrics.get_meter(service_name)
