#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PLATFORM_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

docker compose -f "${PLATFORM_DIR}/compose.yaml" down
echo "环境已停止，实验数据保留在 Docker 数据卷中。"
