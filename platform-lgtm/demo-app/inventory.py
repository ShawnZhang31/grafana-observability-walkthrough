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

from telemetry import (
    SAMPLER,
    configure_telemetry,
    get_high_cardinality,
    get_log_storm_lines,
    set_high_cardinality,
    set_log_storm,
)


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
    # 健康基线：0% 人工失败、20—80 ms 延迟（课程规划 5.3 节场景契约）
    failure_rate: float = 0.0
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


class CardinalityRequest(BaseModel):
    enabled: bool = True


class LogStormRequest(BaseModel):
    enabled: bool = True
    # ge=0：baseline 恢复时发送 {"enabled": false, "lines": 0} 关闭风暴
    lines: int = Field(default=3, ge=0, le=20)


class SamplingRequest(BaseModel):
    ratio: float = Field(ge=0.0, le=1.0)


chaos = ChaosState()


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "健康", "service": SERVICE_NAME}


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


@app.get("/admin/cardinality")
async def get_cardinality() -> dict[str, object]:
    return {"high_cardinality": get_high_cardinality()}


@app.post("/admin/cardinality")
async def post_cardinality(request: CardinalityRequest) -> dict[str, object]:
    result = set_high_cardinality(request.enabled)
    logger.warning("高基数错误设计已切换", extra={"chaos_mode": True})
    return {"message": "高基数错误设计已切换", **result}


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


@app.get("/api/stock/{sku}")
async def get_stock(sku: str) -> dict[str, object]:
    delay_ms = random.randint(chaos.min_delay_ms, chaos.max_delay_ms)
    await asyncio.sleep(delay_ms / 1_000)
    current_span = trace.get_current_span()
    current_span.set_attribute("product.sku", sku)
    current_span.set_attribute("chaos.failure_rate", chaos.failure_rate)
    current_span.set_attribute("inventory.delay_ms", delay_ms)

    storm_lines = get_log_storm_lines()
    if storm_lines:
        for i in range(storm_lines):
            logger.debug(
                "调试日志（日志风暴场景）",
                extra={"sku": sku, "chaos_mode": True},
            )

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
