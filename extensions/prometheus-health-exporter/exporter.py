"""Prometheus Exporter 扩展开发课堂示例。"""

from __future__ import annotations

import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass

from prometheus_client import REGISTRY, start_http_server
from prometheus_client.core import GaugeMetricFamily


@dataclass(frozen=True)
class Target:
    name: str
    url: str


def parse_targets(raw: str) -> list[Target]:
    targets: list[Target] = []
    for item in raw.split(","):
        if not item.strip():
            continue
        name, separator, url = item.partition("=")
        if not separator or not name.strip() or not url.strip():
            raise ValueError(f"目标格式错误: {item!r}，应为 名称=URL")
        targets.append(Target(name=name.strip(), url=url.strip()))
    if not targets:
        raise ValueError("至少需要一个探测目标")
    return targets


class HealthCollector:
    """每次 Prometheus scrape 时同步探测，不在后台定时更新全局 Gauge。"""

    def __init__(self, targets: list[Target], timeout_seconds: float = 2.0) -> None:
        self.targets = targets
        self.timeout_seconds = timeout_seconds

    def collect(self):
        up = GaugeMetricFamily(
            "training_dependency_up",
            "课堂依赖探测是否成功，1 成功，0 失败。",
            labels=["target", "url"],
        )
        latency = GaugeMetricFamily(
            "training_dependency_probe_duration_seconds",
            "课堂依赖探测耗时（秒）。",
            labels=["target", "url"],
        )

        for target in self.targets:
            started = time.perf_counter()
            success = 0.0
            try:
                request = urllib.request.Request(
                    target.url,
                    headers={"User-Agent": "observability-training-exporter/1.0"},
                )
                with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                    success = 1.0 if 200 <= response.status < 300 else 0.0
            except (urllib.error.URLError, TimeoutError, ValueError):
                success = 0.0
            elapsed = time.perf_counter() - started
            up.add_metric([target.name, target.url], success)
            latency.add_metric([target.name, target.url], elapsed)

        yield up
        yield latency


def main() -> None:
    raw_targets = os.getenv(
        "PROBE_TARGETS",
        "订单前台=http://localhost:8080/health,库存服务=http://localhost:8081/health",
    )
    port = int(os.getenv("EXPORTER_PORT", "9108"))
    REGISTRY.register(HealthCollector(parse_targets(raw_targets)))
    start_http_server(port)
    print(f"课堂 Exporter 已在 {port} 端口启动", flush=True)
    while True:
        time.sleep(3600)


if __name__ == "__main__":
    main()
