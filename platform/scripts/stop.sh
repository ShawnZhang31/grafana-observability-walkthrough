#!/usr/bin/env bash
# 停止 OpenSearch 选修课程环境，保留所有数据卷（Prometheus/Grafana/OpenSearch 数据不丢）
# 用法：bash platform/scripts/stop.sh
# 注意：与 LGTM 核心课程环境（platform-lgtm/）互斥运行，本脚本只停止本课程栈。
set -euo pipefail
cd "$(dirname "$0")/.."

docker compose stop
echo "已停止。数据卷保留，下次 start.sh 继续使用。"
