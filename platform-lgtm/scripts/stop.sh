#!/usr/bin/env bash
# 停止 LGTM 核心栈，保留所有数据卷（Prometheus/Loki/Tempo/Grafana 数据不丢）
# 用法：bash platform-lgtm/scripts/stop.sh
# 注意：与 OpenSearch 选修课环境（platform/）互斥运行，本脚本只停止本课程栈。
set -euo pipefail
cd "$(dirname "$0")/.."

docker compose stop
echo "已停止。数据卷保留，下次 start.sh 继续使用。"
