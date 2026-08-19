from __future__ import annotations

import asyncio
import logging
import os
import random
from dataclasses import asdict, dataclass

from fastapi import FastAPI, HTTPException
from opentelemetry import trace
from opentelemetry.trace import Status, StatusCode
from pydantic import BaseModel, Field, model_validator

from telemetry import configure_telemetry


SERVICE_NAME = os.getenv("SERVICE_NAME", "库存服务")

app = FastAPI(title="可观测课堂库存服务", version="1.0.0")
tracer, meter = configure_telemetry(app, SERVICE_NAME)
logger = logging.getLogger(SERVICE_NAME)

stock_checks = meter.create_counter(
    "demo.otel.stock_checks",
    unit="{check}",
    description="通过 OTLP 上报的库存检查数。",
)


@dataclass
class ChaosState:
    failure_rate: float = 0.03
    min_delay_ms: int = 20
    max_delay_ms: int = 80


class ChaosRequest(BaseModel):
    failure_rate: float = Field(ge=0.0, le=1.0)
    min_delay_ms: int = Field(ge=0, le=10_000)
    max_delay_ms: int = Field(ge=0, le=10_000)

    @model_validator(mode="after")
    def validate_delay_range(self):
        if self.max_delay_ms < self.min_delay_ms:
            raise ValueError("最大延迟不能小于最小延迟")
        return self


chaos = ChaosState()


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "健康", "service": SERVICE_NAME}


@app.get("/api/stock/{sku}")
async def get_stock(sku: str) -> dict[str, object]:
    delay_ms = random.randint(chaos.min_delay_ms, chaos.max_delay_ms)
    await asyncio.sleep(delay_ms / 1_000)
    current_span = trace.get_current_span()
    current_span.set_attribute("product.sku", sku)
    current_span.set_attribute("chaos.failure_rate", chaos.failure_rate)
    current_span.set_attribute("inventory.delay_ms", delay_ms)

    if random.random() < chaos.failure_rate:
        current_span.set_status(Status(StatusCode.ERROR, "课堂故障注入"))
        stock_checks.add(1, {"stock.result": "error"})
        logger.error(
            "库存查询被故障注入中断",
            extra={"sku": sku, "chaos_mode": True},
        )
        raise HTTPException(status_code=503, detail="模拟库存故障")

    stock_checks.add(1, {"stock.result": "success"})
    quantity = random.randint(1, 200)
    logger.info("库存查询成功", extra={"sku": sku})
    return {"sku": sku, "available": True, "quantity": quantity}


@app.get("/admin/chaos")
async def get_chaos() -> dict[str, object]:
    return asdict(chaos)


@app.post("/admin/chaos")
async def set_chaos(request: ChaosRequest) -> dict[str, object]:
    chaos.failure_rate = request.failure_rate
    chaos.min_delay_ms = request.min_delay_ms
    chaos.max_delay_ms = request.max_delay_ms
    logger.warning("故障注入参数已更新", extra={"chaos_mode": True})
    return {"message": "故障注入参数已更新", **asdict(chaos)}
