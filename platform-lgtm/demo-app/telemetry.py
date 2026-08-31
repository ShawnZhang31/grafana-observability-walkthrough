"""课堂演示用的统一可观测初始化（LGTM 版）。

数据路径：
1. Prometheus Client 暴露 /metrics，由 Prometheus 拉取（指标主链路）。
2. OpenTelemetry SDK 通过 OTLP 推送日志与 Trace 到 Alloy。
3. OTLP Metrics 默认关闭；OTEL_METRICS_ENABLED=true 时开启，
   仅供第 4 课"OTLP Metrics 对比实验"使用，不是指标主链路。

场景控制接口（由 scripts/scenario 调用）：
- set_traffic(rps, expire_seconds)：流量档位（k6 轮询读取）。
- set_log_storm(lines)：每请求额外打 N 条调试日志。
- set_high_cardinality(enabled)：把随机 SKU 作为指标标签（错误设计演示）。
- DynamicRatioSampler：运行时调整根 Span 采样率（trace-sampling 场景）。
"""

from __future__ import annotations

import json
import logging
import os
import random
import socket
import time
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
from opentelemetry.sdk.trace.sampling import Decision, Sampler, SamplingResult
from opentelemetry.trace import SpanKind
from prometheus_client import Counter, Histogram, make_asgi_app

REQUESTS = Counter(
    "demo_http_requests_total",
    "演示应用收到的 HTTP 请求总数。",
    ["service", "route", "method", "status_code"],
)

# 高基数错误设计的演示指标：把随机 SKU 当作标签，会持续创建新时间序列。
# 与 REQUESTS 分开注册，只有 high-cardinality 场景开启时才产生样本。
REQUESTS_HD = Counter(
    "demo_http_requests_total_hd",
    "演示错误标签设计：把随机 SKU 当作指标标签（高基数教学用）。",
    ["service", "route", "method", "status_code", "sku"],
)

LATENCY = Histogram(
    "demo_http_request_duration_seconds",
    "演示应用 HTTP 请求耗时（秒）。",
    ["service", "route", "method"],
    buckets=(0.01, 0.025, 0.05, 0.1, 0.2, 0.3, 0.5, 1.0, 2.0, 5.0),
)

# 场景控制状态（进程内存，重启即恢复基线）
_state: dict[str, object] = {
    "traffic_rps": 6.0,
    "traffic_expire_at": 0.0,  # monotonic 秒；0 表示永久
    "log_storm_lines": 0,
    "high_cardinality": False,
}


class DynamicRatioSampler(Sampler):
    """根 Span 按比例采样，比例可在运行时调整（trace-sampling 场景）。

    子 Span 跟随父级决策，与 SDK 默认行为一致。这是教学用的简化实现，
    不替代 ParentBased 等生产级采样器。
    """

    def __init__(self) -> None:
        self._ratio = 1.0

    def set_ratio(self, ratio: float) -> None:
        self._ratio = max(0.0, min(1.0, ratio))

    def get_ratio(self) -> float:
        return self._ratio

    def should_sample(self, parent_context, trace_id, name, kind, attributes, links):
        # parent_context 是 OTel Context；父 Span 上下文从当前 Span 上取
        parent = trace.get_current_span(parent_context).get_span_context()
        if parent.is_valid:  # 子 Span：跟随父级决策
            if parent.trace_flags.sampled:
                return SamplingResult(Decision.RECORD_AND_SAMPLE)
            return SamplingResult(Decision.DROP)
        # 根 Span：按当前比例采样
        if random.random() < self._ratio:
            return SamplingResult(Decision.RECORD_AND_SAMPLE)
        return SamplingResult(Decision.DROP)

    def get_description(self) -> str:
        return f"DynamicRatioSampler{{{self._ratio}}}"


SAMPLER = DynamicRatioSampler()


def set_traffic(rps: float, expire_seconds: int = 0) -> dict[str, object]:
    _state["traffic_rps"] = max(0.0, rps)
    if expire_seconds > 0:
        _state["traffic_expire_at"] = time.monotonic() + expire_seconds
    else:
        _state["traffic_expire_at"] = 0.0
    return current_traffic()


def current_traffic() -> dict[str, object]:
    expire_at = float(_state["traffic_expire_at"])
    if expire_at and time.monotonic() >= expire_at:
        # 临时档位到期，自动回基线
        _state["traffic_rps"] = 6.0
        _state["traffic_expire_at"] = 0.0
    return {"rps": _state["traffic_rps"], "expire_at": _state["traffic_expire_at"]}


def set_log_storm(lines: int) -> dict[str, object]:
    _state["log_storm_lines"] = max(0, min(20, int(lines)))
    return {"log_storm_lines": _state["log_storm_lines"]}


def get_log_storm_lines() -> int:
    return int(_state["log_storm_lines"])


def set_high_cardinality(enabled: bool) -> dict[str, object]:
    _state["high_cardinality"] = bool(enabled)
    return {"high_cardinality": _state["high_cardinality"]}


def get_high_cardinality() -> bool:
    return bool(_state["high_cardinality"])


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
    """初始化 Trace、Log 两种信号（指标默认关闭 OTLP 导出），返回 tracer 和 meter。"""

    endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://localhost:4317")
    resource = Resource.create(
        {
            "service.name": service_name,
            "service.instance.id": socket.gethostname(),
            "service.namespace": "可观测课堂",
            "deployment.environment.name": "培训环境",
        }
    )

    tracer_provider = TracerProvider(resource=resource, sampler=SAMPLER)
    tracer_provider.add_span_processor(
        BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint, insecure=True))
    )
    trace.set_tracer_provider(tracer_provider)

    if os.getenv("OTEL_METRICS_ENABLED", "false").lower() == "true":
        metric_reader = PeriodicExportingMetricReader(
            OTLPMetricExporter(endpoint=endpoint, insecure=True),
            export_interval_millis=5_000,
        )
        meter_provider = MeterProvider(resource=resource, metric_readers=[metric_reader])
    else:
        # 对比实验开关关闭时仍创建 MeterProvider，保证应用代码正常计数，
        # 但不挂任何导出 Reader，指标不会离开进程。
        meter_provider = MeterProvider(resource=resource)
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
        started = time.perf_counter()
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
            return response
        finally:
            elapsed = time.perf_counter() - started
            route_object = request.scope.get("route")
            route = getattr(route_object, "path", request.url.path)
            labels = {
                "service": service_name,
                "route": route,
                "method": request.method,
            }
            status = str(status_code)
            if get_high_cardinality() and route not in ("/metrics", "/health", "/admin/chaos", "/admin/cardinality"):
                # 演示高基数：随机 SKU 当作标签值，每次请求都可能创建新序列
                import random

                sku = f"SKU-{random.randint(1000, 999999)}"
                REQUESTS_HD.labels(**labels, status_code=status, sku=sku).inc()
            else:
                REQUESTS.labels(**labels, status_code=status).inc()
            span_context = trace.get_current_span().get_span_context()
            exemplar = None
            if span_context.is_valid:
                exemplar = {"trace_id": f"{span_context.trace_id:032x}"}
            LATENCY.labels(**labels).observe(elapsed, exemplar=exemplar)

    app.mount("/metrics", make_asgi_app())
    return trace.get_tracer(service_name), metrics.get_meter(service_name)
