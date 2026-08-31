from __future__ import annotations

import asyncio
import logging
import os
import random
import uuid

import httpx
from fastapi import FastAPI, HTTPException, Query
from opentelemetry import trace
from opentelemetry.trace import Status, StatusCode
from pydantic import BaseModel, Field

from telemetry import (
    SAMPLER,
    configure_telemetry,
    current_traffic,
    get_log_storm_lines,
    set_log_storm,
    set_traffic,
)


SERVICE_NAME = os.getenv("SERVICE_NAME", "订单前台")
INVENTORY_URL = os.getenv("INVENTORY_URL", "http://localhost:8001")

app = FastAPI(title="可观测课堂订单前台", version="1.0.0")
tracer, meter = configure_telemetry(app, SERVICE_NAME)
logger = logging.getLogger(SERVICE_NAME)

orders = meter.create_counter(
    "demo.otel.orders",
    unit="{order}",
    description="通过 OTLP 上报的订单数。",
)
order_value = meter.create_histogram(
    "demo.otel.order_value",
    unit="CNY",
    description="通过 OTLP 上报的订单金额。",
)


class TrafficRequest(BaseModel):
    rps: float = Field(ge=0.0, le=100.0)
    expire_seconds: int = Field(default=0, ge=0, le=86400)


class LogStormRequest(BaseModel):
    enabled: bool = True
    # ge=0：baseline 恢复时发送 {"enabled": false, "lines": 0} 关闭风暴
    lines: int = Field(default=3, ge=0, le=20)


class SamplingRequest(BaseModel):
    ratio: float = Field(ge=0.0, le=1.0)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "健康", "service": SERVICE_NAME}


@app.get("/admin/scenario")
async def get_scenario() -> dict[str, object]:
    """k6 每个 iteration 轮询这里，读取当前流量档位。"""
    return current_traffic()


@app.post("/admin/scenario")
async def post_scenario(request: TrafficRequest) -> dict[str, object]:
    result = set_traffic(request.rps, request.expire_seconds)
    logger.warning(
        "流量档位已切换",
        extra={"chaos_mode": True},
    )
    return {"message": "流量档位已更新", **result}


@app.get("/admin/logstorm")
async def get_logstorm() -> dict[str, object]:
    return {"log_storm_lines": get_log_storm_lines()}


@app.post("/admin/logstorm")
async def post_logstorm(request: LogStormRequest) -> dict[str, object]:
    result = set_log_storm(request.lines if request.enabled else 0)
    logger.warning("日志风暴参数已更新", extra={"chaos_mode": True})
    return {"message": "日志风暴参数已更新", **result}


@app.get("/admin/sampling")
async def get_sampling() -> dict[str, object]:
    return {"sampling_ratio": SAMPLER.get_ratio()}


@app.post("/admin/sampling")
async def post_sampling(request: SamplingRequest) -> dict[str, object]:
    SAMPLER.set_ratio(request.ratio)
    logger.warning("根 Span 采样率已更新", extra={"chaos_mode": True})
    return {"message": "根 Span 采样率已更新", "sampling_ratio": SAMPLER.get_ratio()}


@app.post("/api/checkout", status_code=201)
async def checkout(sku: str = Query(pattern=r"^[A-Z0-9-]{3,20}$")) -> dict[str, object]:
    current_span = trace.get_current_span()
    current_span.set_attribute("product.sku", sku)

    storm_lines = get_log_storm_lines()
    if storm_lines:
        for i in range(storm_lines):
            logger.debug(
                "调试日志（日志风暴场景）",
                extra={"sku": sku, "chaos_mode": True},
            )

    with tracer.start_as_current_span("检查库存") as stock_span:
        try:
            async with httpx.AsyncClient(timeout=2.0) as client:
                response = await client.get(f"{INVENTORY_URL}/api/stock/{sku}")
            response.raise_for_status()
        except httpx.HTTPError as exc:
            stock_span.record_exception(exc)
            stock_span.set_status(Status(StatusCode.ERROR, "库存服务不可用"))
            logger.error("结算失败：库存服务异常", extra={"sku": sku})
            raise HTTPException(status_code=503, detail="库存服务暂时不可用") from exc

    with tracer.start_as_current_span("创建订单") as order_span:
        await asyncio.sleep(random.uniform(0.01, 0.05))
        order_id = str(uuid.uuid4())
        amount = round(random.uniform(29.0, 499.0), 2)
        order_span.set_attribute("order.id", order_id)
        order_span.set_attribute("order.value", amount)
        orders.add(1, {"order.result": "success", "product.sku": sku})
        order_value.record(amount, {"product.sku": sku})
        logger.info(
            "订单创建成功",
            extra={"sku": sku, "order_id": order_id},
        )
        return {"order_id": order_id, "sku": sku, "amount": amount, "status": "已创建"}
