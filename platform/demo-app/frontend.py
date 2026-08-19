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

from telemetry import configure_telemetry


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


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "健康", "service": SERVICE_NAME}


@app.post("/api/checkout", status_code=201)
async def checkout(sku: str = Query(pattern=r"^[A-Z0-9-]{3,20}$")) -> dict[str, object]:
    current_span = trace.get_current_span()
    current_span.set_attribute("product.sku", sku)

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
