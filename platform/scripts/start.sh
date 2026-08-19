#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PLATFORM_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

if ! command -v docker >/dev/null 2>&1; then
  echo "未找到 Docker，请先安装 Docker Desktop。" >&2
  exit 1
fi

if ! docker info >/dev/null 2>&1; then
  echo "Docker 当前未运行，请启动 Docker Desktop 后重试。" >&2
  exit 1
fi

echo "正在启动可观测课堂环境，首次会下载多个镜像，请耐心等待。"
docker compose -f "${PLATFORM_DIR}/compose.yaml" up -d --build

echo ""
echo "环境已发起，约 1-3 分钟后可使用下列地址："
echo "  Grafana:              http://localhost:3001  (用户名/密码 admin/admin)"
echo "  Prometheus:           http://localhost:9090"
echo "  OpenSearch Dashboards:http://localhost:5601"
echo "  OpenSearch API:       http://localhost:9200"
echo "  订单前台 API:         http://localhost:8080/docs"
echo "  库存服务 API:         http://localhost:8081/docs"
echo ""
echo "运行 ${SCRIPT_DIR}/check.sh 可执行端到端检查。"
