#!/usr/bin/env bash
# 启动 OpenSearch 选修课程环境（OTel → Collector → Data Prepper → OpenSearch）
# 用法：bash platform/scripts/start.sh
# 与 LGTM 核心课程环境（platform-lgtm/）互斥运行，课堂机器不要同时启动两套。
set -euo pipefail
cd "$(dirname "$0")/.."

if ! command -v docker >/dev/null 2>&1; then
  echo "未找到 Docker，请先安装 Docker Desktop。" >&2
  exit 1
fi
if ! docker info >/dev/null 2>&1; then
  echo "Docker 当前未运行，请启动 Docker Desktop 后重试。" >&2
  exit 1
fi

docker compose up -d --build
echo
docker compose ps
echo

# 宿主侧就绪等待：各服务容器内 healthcheck 已覆盖，这里对关键后端轮询 /ready，
# 确保 verify-live-data.sh 执行时后端已可查询。
wait_ready() { # wait_ready <名称> <URL> <超时秒>
  echo -n "等待 $1 就绪"
  local deadline=$((SECONDS + $3))
  until curl -sf -o /dev/null "$2"; do
    if ((SECONDS >= deadline)); then
      echo "……超时（$3s）：$1 未就绪，请查看 docker compose logs $1"
      return 1
    fi
    sleep 2
  done
  echo "……就绪"
}

wait_ready OpenSearch http://localhost:9200/_cluster/health 180
wait_ready Data-Prepper http://localhost:4900/metrics/prometheus 120
wait_ready Prometheus http://localhost:9090/-/ready 60
wait_ready Grafana http://localhost:3001/api/health 120
wait_ready Collector http://localhost:13133/ 60
wait_ready 订单前台 http://localhost:8080/health 90
wait_ready 库存服务 http://localhost:8081/health 90
wait_ready OpenSearch-Dashboards http://localhost:5601/api/status 120

echo
echo "环境就绪。执行自检：bash platform/scripts/verify-live-data.sh"
echo "  Grafana:              http://localhost:3001  (admin/admin)"
echo "  Prometheus:           http://localhost:9090"
echo "  OpenSearch API:       http://localhost:9200"
echo "  OpenSearch Dashboards:http://localhost:5601"
echo "  订单前台:             http://localhost:8080/docs"
echo "  库存服务:             http://localhost:8081/docs"
