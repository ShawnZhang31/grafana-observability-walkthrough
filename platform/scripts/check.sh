#!/usr/bin/env bash
set -euo pipefail

failures=0

check_url() {
  local name="$1"
  local url="$2"
  if curl -fsS --max-time 5 "${url}" >/dev/null; then
    echo "✓ ${name} 可访问"
  else
    echo "✗ ${name} 不可访问: ${url}"
    failures=$((failures + 1))
  fi
}

echo "一、服务连通性"
check_url "订单前台" "http://localhost:8080/health"
check_url "库存服务" "http://localhost:8081/health"
check_url "Prometheus" "http://localhost:9090/-/ready"
check_url "Grafana" "http://localhost:3001/api/health"
check_url "OpenSearch" "http://localhost:9200/_cluster/health"
check_url "OpenSearch Dashboards" "http://localhost:5601/api/status"
check_url "OpenTelemetry Collector" "http://localhost:13133/"

echo ""
echo "二、数据流"
traffic_value="$(curl -fsSG --data-urlencode 'query=sum(rate(demo_http_requests_total{service="订单前台",route="/api/checkout"}[1m])) > 0' http://localhost:9090/api/v1/query 2>/dev/null || true)"
if printf '%s' "${traffic_value}" | grep -q '"result":\[{'; then
  echo "✓ Prometheus 已接收实时业务指标"
else
  echo "✗ Prometheus 尚未查到业务指标"
  failures=$((failures + 1))
fi

trace_count="$(curl -fsS 'http://localhost:9200/otel-v1-apm-span-*/_count' 2>/dev/null || true)"
if printf '%s' "${trace_count}" | grep -Eq '"count":[[:space:]]*[1-9][0-9]*'; then
  echo "✓ OpenSearch 已接收 Trace 文档"
else
  echo "✗ OpenSearch 尚未查到 Trace 文档"
  failures=$((failures + 1))
fi

log_count="$(curl -fsS 'http://localhost:9200/logs-otel-v1-*/_count' 2>/dev/null || true)"
if printf '%s' "${log_count}" | grep -Eq '"count":[[:space:]]*[1-9][0-9]*'; then
  echo "✓ OpenSearch 已接收日志文档"
else
  echo "✗ OpenSearch 尚未查到日志文档"
  failures=$((failures + 1))
fi

if [ "${failures}" -eq 0 ]; then
  echo ""
  echo "全部检查通过，实时实训环境可用。"
else
  echo ""
  echo "共有 ${failures} 项检查未通过。首次启动时可等待 1-3 分钟再试。" >&2
  exit 1
fi
